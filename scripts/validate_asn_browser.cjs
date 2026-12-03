async (page) => {
  // Run in an open Playwright CLI session on the IPGlobe local map.
  const base = new URL(page.url()).origin, checks = {}, errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const assert = (condition, message) => {if (!condition) throw new Error(message);};
  async function settled(expected = {}) {
    // Full London intersections plus deliberate busy retries can exceed 30s.
    const deadline = Date.now() + 60000;
    while (Date.now() < deadline) {
      const result = await page.evaluate(async expected => {
        const {state} = await import('/app.js');
        const r = state.result;
        if (!r || !Object.entries(expected).every(([k,v]) => JSON.stringify(k === 'geographic_sources' ? r.sources.map(s=>s.id) : r.query[k]) === JSON.stringify(v))) return null;
        return r;
      }, expected);
      if (result) return result;
      await page.waitForTimeout(100);
    }
    throw new Error('Query did not settle: '+JSON.stringify(expected));
  }
  await page.goto(base);
  await page.reload();
  await page.setViewportSize({width:1440,height:960});
  await settled();
  assert(await page.getByRole('combobox',{name:'ASN dataset',exact:true}).isDisabled(), 'ASN dataset control must explain its inactive state');
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('13335');
  const all = await settled({asn:13335});
  const readyAsn = await page.evaluate(async()=>{const {state}=await import('/app.js');return state.status.sources.filter(s=>s.asn_dataset && s.enabled && s.status==='ready').map(s=>s.id).sort();});
  assert(JSON.stringify(all.asn_filter.sources.map(s=>s.source).sort())===JSON.stringify(readyAsn) && all.total_observations>0, 'Default ASN datasets failed');
  assert(all.total_observations===all.map.features.reduce((a,f)=>a+f.properties.observations,0), 'ASN map lost segments');
  assert(all.total_geographic_observations===all.map.features.reduce((a,f)=>a+f.properties.geographic_observations,0), 'ASN map lost geographic parents');
  assert(await page.locator('#count-unit').textContent()==='matched range segments', 'Count unit is ambiguous');
  checks.completeSegmentAndParentCounts = true;
  await page.getByRole('checkbox',{name:/ipapi.is Free Geolocation/}).uncheck();
  await page.getByRole('checkbox',{name:/ipgeo Community/}).uncheck();
  const onlyDbip = await settled({geographic_sources:['dbip-city']});
  assert(onlyDbip.results.length && onlyDbip.results.every(r=>r.source==='dbip-city' && r.native_asn===null && r.asn===13335 && r.asn_matches.length), 'DB-IP without native ASN failed');
  checks.geographicSourceWithoutNativeAsn = true;
  await page.getByRole('combobox',{name:'ASN dataset',exact:true}).selectOption('dbip-asn');
  const selected = await settled({asn_sources:['dbip-asn']});
  assert(selected.total_observations>0 && selected.results.every(r=>r.asn_matches.every(m=>m.source==='dbip-asn')), 'Selected ASN dataset failed');
  checks.specificAsnDataset = true;
  await page.context().grantPermissions(['clipboard-read','clipboard-write']);
  await page.getByRole('button',{name:'Copy CLI command'}).click();
  const command = await page.evaluate(()=>navigator.clipboard.readText());
  assert(command.includes('--asn 13335') && command.includes('--asn-source dbip-asn') && command.includes('--source dbip-city'), 'Copied command lost ASN dataset');
  checks.cliCopyRetainsDataset = true;
  const selectedHash = new URL(page.url()).hash;
  assert(selectedHash.includes('asn_source=dbip-asn'), 'Hash lost ASN dataset');
  await page.reload();
  await settled({asn:13335,asn_sources:['dbip-asn']});
  assert(await page.getByRole('combobox',{name:'ASN dataset',exact:true}).inputValue()==='dbip-asn', 'Reload lost dataset selection');
  checks.hashRestoresDataset = true;

  await page.goto(`${base}/#lat=51.507400&lon=-0.127800&radius=25&family=both&place=London&source=ipapi&asn=13335`);
  await page.reload();
  const london = await settled({asn:13335,latitude:51.5074});
  assert(london.total_observations>0 && london.results.every(r=>r.source==='ipapi' && r.native_asn===null && r.asn===13335), 'ipapi without native ASN failed');
  assert(london.results.some(r=>r.start_ip!==r.geographic_start_ip || r.end_ip!==r.geographic_end_ip), 'No clipped real range was displayed');
  checks.ipapiAndClippedRanges = true;
  await page.locator('#range-rows tr').first().click();
  await page.getByText('Range boundaries & provenance',{exact:true}).click();
  assert(await page.locator('.popup-evidence').textContent().then(t=>t.includes('Geographic range:') && t.includes('Snapshot')), 'Popup lost range provenance');
  checks.popupBoundaryEvidence = true;
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button',{name:'Export JSON'}).click();
  const download = await downloadPromise;
  await download.saveAs('output/playwright/asn-export.json');
  checks.jsonExportWithEvidence = true;
  await page.getByRole('button',{name:'Fit map to search area'}).click();
  await settled();
  await page.getByRole('radio',{name:'IPv6',exact:true}).check();
  const ipv6 = await settled({family:'ipv6'});
  assert(ipv6.total_observations>0 && ipv6.results.every(r=>r.family===6 && r.asn_matches.length), 'IPv6 ASN intersections failed');
  checks.ipv6AsnIntersections = true;
  await page.getByRole('combobox',{name:'ASN dataset',exact:true}).selectOption('ipscope');
  await settled({asn_sources:['ipscope']});
  checks.alternateAsnDataset = true;
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('4294967295');
  await settled({asn:4294967295});
  assert(await page.locator('#empty-state').textContent().then(t=>t.includes('No matching ASN intervals')), 'Empty result guidance failed');
  checks.emptyResultGuidance = true;
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('invalid');
  await page.waitForFunction(()=>document.getElementById('query-state').classList.contains('error'));
  assert(await page.getByRole('button',{name:'Export JSON'}).isDisabled(), 'Invalid ASN exported stale data');
  checks.invalidAsnClearsStaleExport = true;
  await page.getByRole('button',{name:'Reset filters',exact:true}).click();
  await settled({asn:null,family:'both',asn_sources:null});
  assert(await page.getByRole('combobox',{name:'ASN dataset',exact:true}).isDisabled() && await page.locator('#count-unit').textContent()==='range observations', 'Reset did not restore unfiltered semantics');
  checks.resetCountSemantics = true;

  let busyResponses = 0;
  await page.route('**/api/search?**', async route => {
    if (busyResponses++ < 5) await route.fulfill({status:429,contentType:'application/json',body:JSON.stringify({detail:'A query is still running. Please retry in a moment.'})});
    else await route.continue();
  });
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('13335');
  await settled({asn:13335});
  await page.unroute('**/api/search?**');
  assert(busyResponses >= 6, 'Pending local query was not retried');
  checks.busyQueryRetry = true;

  await page.setViewportSize({width:390,height:844});
  await page.getByRole('button',{name:'Filters',exact:true}).click();
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('13335');
  await settled({asn:13335});
  await page.getByRole('combobox',{name:'ASN dataset',exact:true}).selectOption('iplocate-asn');
  await settled({asn_sources:['iplocate-asn']});
  await page.getByRole('combobox',{name:'ASN dataset',exact:true}).scrollIntoViewIfNeeded();
  await page.screenshot({path:'output/playwright/ipglobe-asn-mobile.png'});
  assert(!await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth), 'Mobile ASN control overflows');
  checks.mobileDatasetControl = true;
  await page.getByRole('button',{name:'Close filters',exact:true}).last().click();
  await page.setViewportSize({width:1440,height:960});
  await page.screenshot({path:'output/playwright/ipglobe-asn-desktop.png'});
  assert(errors.length===0, 'Browser exceptions: '+errors.join('; '));
  checks.noBrowserExceptions = true;
  return {checkedAt:new Date().toISOString(),checks,dbipSegments:onlyDbip.total_observations,londonIpapiSegments:london.total_observations,ipv6Segments:ipv6.total_observations};
}
