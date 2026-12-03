async (page) => {
  // Run with: playwright-cli --session ipglobe run-code --filename scripts/validate_map_browser.cjs
  // The session must already be open on an IPGlobe local map.
  const base = new URL(page.url()).origin;
  const checks = {};
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const assert = (value, message) => { if (!value) throw new Error(message); };
  async function waitForMap(predicate, argument = {}) {
    const deadline = Date.now() + 20000;
    while (Date.now() < deadline) {
      const result = await page.evaluate(predicate, argument);
      if (result) return result;
      await page.waitForTimeout(100);
    }
    throw new Error('Map condition timed out: ' + JSON.stringify(argument));
  }
  async function settled(expected = {}) {
    return waitForMap(async expected => {
      const {state,map} = await import('/app.js');
      if (!state.result) return false;
      const q = state.result.query;
      if (!Object.entries(expected).every(([key,value]) => key === 'label' ? state.label.includes(value) : typeof value === 'number' ? Math.abs(q[key]-value)<1e-8 : q[key] === value)) return false;
      return {query: state.result.query, total: state.result.total_observations,
        families: [...new Set(state.result.results.map(r => r.family))],
        asns: [...new Set(state.result.results.map(r => r.asn))],
        sources: [...new Set(state.result.results.map(r => r.source))],
        nativeAsn: state.result.results.find(r => r.asn)?.asn,
        weights: state.result.map.features.reduce((a,f) => a + f.properties.observations, 0),
        locations: state.result.map.total_locations, zoom: map.getZoom()};
    }, expected);
  }
  await page.goto(base);
  await page.reload();
  await page.setViewportSize({width: 1440, height: 960});
  const initial = await settled();
  assert(initial.total > 0 && initial.total === initial.weights, 'Initial complete weighted map failed');
  checks.initialCompleteMap = true;
  await waitForMap(async () => {const {map}=await import('/app.js'); return !map.isMoving() && map.isSourceLoaded('observations') && map.queryRenderedFeatures({layers:['clusters']}).length > 0;});
  const target = await page.evaluate(async () => {
    const {map,state} = await import('/app.js');
    const center = map.project([state.lon,state.lat]);
    const area = document.getElementById('map').getBoundingClientRect();
    const options = map.queryRenderedFeatures({layers:['clusters']}).map(f=>({f,p:map.project(f.geometry.coordinates)}))
      .filter(({p})=>p.x>280 && p.y>90 && p.y<area.height-75 && Math.hypot(p.x-center.x,p.y-center.y)>45)
      .sort((a,b)=>b.f.properties.observations-a.f.properties.observations);
    const selected=options[0];
    return selected ? {x:area.x+selected.p.x,y:area.y+selected.p.y,zoom:map.getZoom()} : null;
  });
  assert(target, 'No visible cluster could be selected');
  await page.mouse.click(target.x,target.y);
  await waitForMap(async zoom=>{const {map}=await import('/app.js');return map.getZoom()>zoom+.1;},target.zoom);
  checks.clusterExpansion = true;
  await page.getByRole('button',{name:'Fit map to search area'}).click();
  await settled();

  await page.getByRole('spinbutton',{name:'Search radius in kilometers'}).fill('10');
  const smaller = await settled({radius_km:10});
  assert(smaller.total <= initial.total && smaller.weights === smaller.total, 'Radius change failed');
  checks.adjustableRadius = true;
  await page.getByRole('radio',{name:'IPv6',exact:true}).check();
  const ipv6 = await settled({family:'ipv6'});
  assert(ipv6.total > 0 && ipv6.families.every(f=>f===6), 'IPv6 filter failed');
  checks.ipv6Filter = true;
  await page.getByRole('button',{name:'Reset filters',exact:true}).click();
  await settled({family:'both',asn:null});
  await page.getByRole('checkbox',{name:/DB-IP City Lite/}).uncheck();
  await page.getByRole('checkbox',{name:/ipapi.is Free Geolocation/}).uncheck();
  await waitForMap(async()=>{const {state}=await import('/app.js');return state.result && state.result.sources.length===1 && state.result.sources[0].id==='ipgeo-community';});
  const native = await settled();
  assert(native.total > 0 && native.sources.every(s=>s==='ipgeo-community') && native.nativeAsn, 'Source filter failed');
  checks.sourceFilter = true;
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill(String(native.nativeAsn));
  const asn = await settled({asn:native.nativeAsn});
  assert(asn.total > 0 && asn.asns.every(n=>n===native.nativeAsn), 'Intersected ASN filter failed');
  checks.intersectedAsnFilter = true;
  await page.getByRole('radio',{name:'IPv4',exact:true}).check();
  const ipv4 = await settled({family:'ipv4'});
  assert(ipv4.families.every(f=>f===4), 'IPv4 filter failed');
  checks.ipv4Filter = true;
  await page.getByRole('checkbox',{name:/ipgeo Community/}).uncheck();
  await page.waitForFunction(()=>document.getElementById('query-state').textContent.includes('Select at least one'));
  assert(await page.getByRole('button',{name:'Export JSON'}).isDisabled(), 'Empty source selection exported stale data');
  checks.emptySourceSelection = true;
  await page.getByRole('button',{name:'Reset filters',exact:true}).click();
  await settled({family:'both',asn:null});
  await page.getByRole('combobox',{name:'Search location'}).fill('Londo, GB');
  await page.locator('#place-suggestions').waitFor({state:'visible'});
  assert(await page.locator('#place-suggestions button').count()>0,'Local autocomplete returned no candidates');
  await page.locator('#place-suggestions button').first().click();
  checks.autocompleteSuggestions = true;
  const london = await settled({label:'London'});
  assert(london.query.latitude > 50 && london.query.longitude < 1 && london.total > 0, 'Place search failed');
  checks.localPlaceSearch = true;

  await page.getByRole('spinbutton',{name:'Search radius in kilometers'}).fill('2001');
  await page.waitForFunction(()=>document.getElementById('query-state').classList.contains('error'));
  assert(await page.getByRole('button',{name:'Export JSON'}).isDisabled(), 'Invalid radius retained a stale export');
  await page.getByRole('spinbutton',{name:'Search radius in kilometers'}).fill('5');
  await settled({radius_km:5});
  checks.invalidInputClearsStaleData = true;

  await page.getByRole('combobox',{name:'Search location'}).fill('-33.4489, -70.6693');
  await page.getByRole('button',{name:'Search',exact:true}).click();
  await settled({latitude:-33.4489,longitude:-70.6693});
  checks.coordinateSearch = true;
  await waitForMap(async()=>{const {map}=await import('/app.js');return !map.isMoving();});
  const drag = await page.locator('.center-pin').boundingBox();
  await page.mouse.move(drag.x+drag.width/2,drag.y+drag.height/2);
  await page.mouse.down();
  await page.mouse.move(drag.x+drag.width/2+30,drag.y+drag.height/2+15,{steps:8});
  await page.mouse.up();
  await waitForMap(async()=>{const {state}=await import('/app.js');return state.result && Math.abs(state.result.query.longitude+70.6693)>1e-4;});
  checks.draggableCenter = true;
  await waitForMap(async()=>{const {map}=await import('/app.js');return !map.isMoving();});
  const emptyMapPoint = await page.evaluate(async()=>{
    const {map}=await import('/app.js');
    const rect=document.getElementById('map').getBoundingClientRect();
    for (const x of [100,rect.width-150,rect.width-90,rect.width*.3]) {
      for (const y of [110,rect.height*.35,rect.height*.55]) {
        if (!map.queryRenderedFeatures([x,y],{layers:['clusters','points']}).length) return {x:rect.x+x,y:rect.y+y,empty:true};
      }
    }
    return {empty:false};
  });
  assert(emptyMapPoint.empty,'Could not find a clear map position');
  const beforeClick = await settled();
  await page.mouse.click(emptyMapPoint.x,emptyMapPoint.y);
  await waitForMap(async previous=>{const {state}=await import('/app.js');return state.result && Math.abs(state.result.query.longitude-previous)>1e-5;},beforeClick.query.longitude);
  checks.mapClickChangesCenter = true;

  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button',{name:'Export JSON'}).click();
  const download = await downloadPromise;
  await download.saveAs('output/playwright/map-export.json');
  checks.jsonExport = true;
  await page.context().grantPermissions(['clipboard-read','clipboard-write']);
  await page.getByRole('button',{name:'Copy CLI command'}).click();
  const command = await page.evaluate(()=>navigator.clipboard.readText());
  assert(command.includes('ipglobe') && command.includes('--radius 5km') && command.includes('--format json'), 'CLI copy failed');
  checks.cliCommandCopy = true;
  await page.getByRole('button',{name:'Data & licenses'}).click();
  assert(await page.getByRole('dialog').isVisible(), 'Source provenance dialog failed');
  await page.getByRole('button',{name:'Close data sources'}).click();
  checks.licenseDialog = true;

  await page.setViewportSize({width:390,height:844});
  await page.getByRole('button',{name:'Filters',exact:true}).click();
  await page.waitForFunction(()=>document.getElementById('filters').getBoundingClientRect().left>=0);
  assert(await page.getByRole('spinbutton',{name:'Search radius in kilometers'}).isVisible(), 'Mobile filters are not usable');
  await page.getByRole('button',{name:'Close filters',exact:true}).last().click();
  await page.waitForFunction(()=>document.getElementById('filters').getBoundingClientRect().right<=1);
  const overflow = await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth);
  assert(!overflow,'Mobile viewport overflows horizontally');
  await page.screenshot({path:'output/playwright/ipglobe-mobile.png'});
  checks.mobileControls = true;
  assert(!errors.length,`Browser exceptions: ${errors.join('; ')}`);
  checks.noBrowserExceptions = true;
  await page.setViewportSize({width:1440,height:960});
  return {checkedAt:new Date().toISOString(),checks,initialObservations:initial.total,initialLocations:initial.locations,nativeAsn:native.nativeAsn,ipv6Observations:ipv6.total};
}
