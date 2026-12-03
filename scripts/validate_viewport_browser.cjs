async (page) => {
  // Run through Playwright CLI against a running map with real snapshots.
  const base = new URL(page.url()).origin, checks = {}, samples = [], errors = [];
  let stage = 'initial';
  page.on('pageerror', error => errors.push(error.message));
  const assert = (value, message) => {if (!value) throw new Error(message);};
  async function wait(predicate, argument = {}, stableFor = 0) {
    let previous = '', since = 0;
    const deadline = Date.now() + 30000;
    while (Date.now() < deadline) {
      const value = await page.evaluate(predicate, argument);
      if (value) {
        const key = JSON.stringify(value.result?.query || value);
        if (key !== previous) {previous = key; since = Date.now();}
        if (Date.now() - since >= stableFor) return value;
      } else {previous = ''; since = 0;}
      await page.waitForTimeout(100);
    }
    const diagnostic = await page.evaluate(async()=>{const {state,map,viewportBounds}=await import('/app.js');return {query:state.result?.query,loaded:map?.loaded(),source:map?.isSourceLoaded('observations'),moving:map?.isMoving(),bounds:map?viewportBounds():null,status:document.getElementById('query-state').textContent};});
    throw new Error('Viewport condition timed out at ' + stage + ': ' + JSON.stringify(diagnostic));
  }
  async function settled() {
    return wait(async () => {
      const {state,map,viewportBounds} = await import('/app.js');
      const result = state.result;
      if (!result || !map) return null;
      const current = viewportBounds();
      if (map.isMoving() || !map.loaded() || !result.query.bounds || !Object.entries(current).every(([k,v])=>Math.abs(result.query.bounds[k]-v)<1e-8)) return null;
      return {result,zoom:map.getZoom(),center:map.getCenter().toArray(),display:{total:document.getElementById('observation-count').textContent,locations:document.getElementById('location-count').textContent,rows:document.querySelectorAll('#range-rows tr').length,counts:Object.fromEntries([...document.querySelectorAll('[id^="count-"]')].filter(n=>n.id!=='count-unit' && n.id!=='count-note').map(n=>[n.id.slice(6),n.textContent]))}};
    }, {}, 250);
  }
  async function verify(name) {
    stage = name;
    const snapshot = await settled(), r = snapshot.result, b = r.query.bounds;
    const inside = (lon,lat) => lat>=b.south && lat<=b.north && (b.west<=b.east ? lon>=b.west && lon<=b.east : lon>=b.west || lon<=b.east);
    assert(r.scope.kind==='viewport' && r.map.scope.kind==='viewport','Result scope is ambiguous');
    assert(r.results.every(row=>inside(row.longitude,row.latitude)),'Table includes a location outside the viewport');
    assert(r.map.features.reduce((sum,f)=>sum+f.properties.observations,0)===r.total_observations,'Visible observation weights lost');
    assert(r.map.features.reduce((sum,f)=>sum+f.properties.locations,0)===r.map.total_locations,'Visible location weights lost');
    const display = snapshot.display;
    assert(Number(display.total.replaceAll(',',''))===r.total_observations && Number(display.locations.replaceAll(',',''))===r.map.total_locations,`Visible counters are stale at ${name}: ${JSON.stringify(display)}`);
    assert(display.rows===r.returned,'Visible table is stale');
    const compact = new Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:1});
    assert(Object.entries(display.counts).every(([sid,count])=>count===compact.format(r.map.source_counts[sid]||0)),'Source badges are stale');
    samples.push({name,query:r.query,observations:r.total_observations,locations:r.map.total_locations,returned:r.returned,zoom:snapshot.zoom});
    return snapshot;
  }
  await page.goto(base); await page.reload();
  await page.setViewportSize({width:1440,height:960});
  const initial = await verify('Initial fitted radius');
  assert(initial.result.total_observations>200 && initial.result.returned===200,'Real initial sample is incomplete');
  checks.initialVisibleScope = true;
  const rect = await page.locator('#map').boundingBox();
  await page.mouse.move(rect.x+rect.width*.6,rect.y+rect.height*.4);
  await page.mouse.wheel(0,-600);
  await page.waitForTimeout(500);
  await wait(async zoom=>{const {map}=await import('/app.js');return map.getZoom()>zoom+.2;},initial.zoom);
  const zoomed = await verify('Mouse wheel zoom');
  assert(zoomed.result.total_observations<initial.result.total_observations && zoomed.result.map.total_locations<initial.result.map.total_locations,'Zoom did not narrow totals');
  assert(zoomed.result.query.radius_km===25 && zoomed.result.query.latitude===initial.result.query.latitude,'Zoom changed the search constraints');
  checks.zoomUpdatesCountersTableAndSources = true;
  await page.mouse.move(rect.x+rect.width*.65,rect.y+rect.height*.4);
  await page.mouse.down(); await page.mouse.move(rect.x+rect.width*.65-160,rect.y+rect.height*.4+60,{steps:12}); await page.mouse.up();
  const panned = await verify('Mouse drag pan');
  assert(Math.abs(panned.result.query.bounds.west-zoomed.result.query.bounds.west)>1e-5,'Pan did not update the viewport');
  checks.panUpdatesVisibleScope = true;

  await page.evaluate(async()=>{const {map}=await import('/app.js');map.jumpTo({center:[-75,-33],zoom:12});});
  const outside = await verify('Viewport outside the search circle');
  assert(outside.result.total_observations===0 && outside.result.map.total_locations===0 && !outside.result.returned,'Outside viewport retained stale results');
  checks.emptyViewClearsResults = true;
  await page.getByRole('button',{name:'Fit map to search area'}).click();
  const fitted = await verify('Fit search area');
  assert(fitted.result.total_observations===initial.result.total_observations,'Fit did not restore the complete radius');
  checks.fitRestoresRadiusResults = true;

  await wait(async()=>{const {map}=await import('/app.js');return map.isSourceLoaded('observations') && map.queryRenderedFeatures({layers:['clusters']}).length>0;});
  const cluster = await page.evaluate(async()=>{
    const {map,state}=await import('/app.js'), rect=document.getElementById('map').getBoundingClientRect(), center=map.project([state.lon,state.lat]);
    const candidates=map.queryRenderedFeatures({layers:['clusters']}).map(f=>({f,p:map.project(f.geometry.coordinates)})).filter(({p})=>p.x>280 && p.y>90 && p.y<rect.height-75 && Math.hypot(p.x-center.x,p.y-center.y)>45).sort((a,b)=>b.f.properties.observations-a.f.properties.observations);
    return candidates.length ? {x:rect.x+candidates[0].p.x,y:rect.y+candidates[0].p.y} : null;
  });
  assert(cluster,'No visible cluster could be clicked');
  await page.mouse.click(cluster.x,cluster.y);
  await wait(async zoom=>{const {map}=await import('/app.js');return map.getZoom()>zoom+.1;},fitted.zoom);
  const expanded = await verify('Cluster expansion');
  assert(expanded.result.total_observations<initial.result.total_observations,'Cluster expansion did not update totals');
  checks.clusterExpansionUpdatesResults = true;

  // Hold an old response until the next camera position has already settled.
  let release, seen;
  const held = new Promise(resolve=>{release=resolve;}), captured = new Promise(resolve=>{seen=resolve;});
  let first = true;
  await page.route('**/api/search?**',async route=>{
    if (!first) {await route.continue(); return;}
    first=false; const response=await route.fetch(); seen(); await held;
    try {await route.fulfill({response});} catch { /* Navigation aborted this superseded request. */ }
  });
  await page.evaluate(async()=>{const {map}=await import('/app.js');map.jumpTo({zoom:map.getZoom()+.5});});
  await Promise.race([captured,page.waitForTimeout(15000).then(()=>{throw new Error('Old viewport response was not intercepted');})]);
  await page.evaluate(async()=>{const {map}=await import('/app.js');map.jumpTo({zoom:map.getZoom()+.5});});
  const latest = await verify('Latest viewport during overlapping requests');
  release(); await page.waitForTimeout(300); await page.unroute('**/api/search?**');
  const afterOld = await settled();
  assert(JSON.stringify(afterOld.result.query.bounds)===JSON.stringify(latest.result.query.bounds),'Old response overwrote the new view');
  checks.supersededResponseCannotOverwriteView = true;
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('invalid');
  await page.evaluate(async()=>{const {map}=await import('/app.js');map.jumpTo({zoom:map.getZoom()+.1});});
  await page.waitForTimeout(500);
  assert(await page.getByRole('button',{name:'Export JSON'}).isDisabled() && await page.locator('#query-state').textContent().then(t=>t.includes('Enter an ASN')),'Viewport movement bypassed invalid input');
  checks.invalidFilterRemainsInvalidAfterZoom = true;
  await page.getByRole('button',{name:'Reset filters',exact:true}).click();
  await page.getByRole('button',{name:'Fit map to search area'}).click(); await settled();
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('13335'); await settled();
  await page.getByRole('combobox',{name:'ASN dataset',exact:true}).selectOption('dbip-asn'); await settled();
  await page.getByRole('checkbox',{name:/ipapi.is Free Geolocation/}).uncheck();
  await page.getByRole('checkbox',{name:/ipgeo Community/}).uncheck(); await settled();
  await page.getByRole('radio',{name:'IPv6',exact:true}).check();
  const filtered = await settled(); assert(filtered.result.results.length,'No real IPv6 ASN observation available');
  const focus = filtered.result.results[0];
  await page.evaluate(async focus=>{const {map}=await import('/app.js');map.jumpTo({center:[focus.longitude,focus.latitude],zoom:13});},focus);
  const narrowed = await verify('IPv6, source and ASN dataset retained after zoom');
  assert(narrowed.result.results.length && narrowed.result.results.every(r=>r.family===6 && r.source==='dbip-city' && r.asn===13335 && r.asn_matches.every(m=>m.source==='dbip-asn')),'Zoom lost active filters or ASN boundaries');
  checks.activeFiltersSurviveViewportChanges = true;
  await page.context().grantPermissions(['clipboard-read','clipboard-write']);
  await page.getByRole('button',{name:'Copy CLI command'}).click();
  const command = await page.evaluate(()=>navigator.clipboard.readText());
  assert(command.includes('--bounds=') && command.includes('--asn-source dbip-asn') && command.includes('--family ipv6'),'CLI command lost visible bounds or filters');
  checks.copiedCliIncludesViewport = true;
  const downloadPromise=page.waitForEvent('download'); await page.getByRole('button',{name:'Export JSON'}).click();
  await (await downloadPromise).saveAs('output/playwright/viewport-export.json');
  checks.exportContainsVisibleScope = true;
  const beforeReload = await settled(); await page.reload();
  const restored = await verify('Restored camera and filters');
  assert(Math.abs(restored.zoom-beforeReload.zoom)<1e-4 && Math.abs(restored.center[0]-beforeReload.center[0])<1e-6 && restored.result.query.asn===13335,'Reload did not restore camera and filters');
  checks.hashRestoresCameraAndFilters = true;
  await page.screenshot({path:'output/playwright/ipglobe-viewport-desktop.png'});
  await page.setViewportSize({width:390,height:844});
  const mobile = await verify('Mobile viewport resize');
  assert(mobile.result.query.bounds.east-mobile.result.query.bounds.west < restored.result.query.bounds.east-restored.result.query.bounds.west,'Resize did not update map bounds');
  assert(!await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),'Mobile viewport overflows');
  await page.screenshot({path:'output/playwright/ipglobe-viewport-mobile.png'});
  checks.responsiveViewportUpdatesResults = true;
  assert(!errors.length,'Browser exceptions: '+errors.join('; ')); checks.noBrowserExceptions = true;
  await page.setViewportSize({width:1440,height:960}); await settled();
  return {checkedAt:new Date().toISOString(),checks,samples,copyCommand:command};
}
