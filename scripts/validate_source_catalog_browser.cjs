async (page) => {
  const base=new URL(page.url()).origin, checks={}, errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const assert=(value,message)=>{if(!value)throw new Error(message);};
  async function settled(predicate=()=>true) {
    const deadline=Date.now()+30000;
    while(Date.now()<deadline) {
      const r=await page.evaluate(async()=>{const {state,map}=await import('/app.js');return state.result && !map.isMoving() ? state.result : null;});
      if(r && predicate(r))return r;
      await page.waitForTimeout(100);
    }
    throw new Error('Catalogue query did not settle');
  }
  await page.goto(base);await page.reload();await page.setViewportSize({width:1440,height:960});
  await settled();
  const status=await (await page.request.get(base+'/api/status')).json();
  assert(status.sources.length===10 && status.sources.every(s=>s.status==='ready'),'Operational catalogue is not fully ready');
  assert(!status.sources.some(s=>['ip2location','maxmind','geofeeds','ip-api-dev'].includes(s.id)),'Unsupported placeholders remain');
  assert(await page.locator('#data-status').textContent()==='10 local datasets ready','Dataset status badge is stale');
  checks.onlyImplementedSourcesListed=true;
  await page.getByRole('button',{name:'Data & licenses'}).click();
  const licenses=await page.locator('#license-sources').textContent();
  assert(licenses.includes('IPinfo Lite (community mirror)') && licenses.includes('Alice39s') && !licenses.includes('MaxMind'),'Mirror provenance or retired-source cleanup is missing');
  await page.getByRole('button',{name:'Close data sources'}).click();
  checks.mirrorDistributionIsExplicit=true;
  await page.getByRole('textbox',{name:'Filter by ASN'}).fill('13335');
  await settled(r=>r.query.asn===13335);
  await page.getByRole('combobox',{name:'ASN dataset',exact:true}).selectOption('ipinfo');
  const ipinfo=await settled(r=>JSON.stringify(r.query.asn_sources)==='["ipinfo"]');
  assert(ipinfo.total_observations>0 && ipinfo.results.every(r=>r.asn===13335 && r.asn_matches.every(m=>m.source==='ipinfo' && m.license==='CC-BY-SA-4.0')),'IPinfo filtering or license provenance failed');
  assert(ipinfo.map.features.reduce((n,f)=>n+f.properties.observations,0)===ipinfo.total_observations,'IPinfo visible weights failed');
  checks.ipinfoAsnFilterAndCompleteWeights=true;
  await page.getByRole('checkbox',{name:/ipapi.is Free Geolocation/}).uncheck();
  await page.getByRole('checkbox',{name:/ipgeo Community/}).uncheck();
  const dbip=await settled(r=>r.sources.length===1 && r.sources[0].id==='dbip-city');
  assert(dbip.results.length && dbip.results.every(r=>r.native_asn===null && r.asn_matches.every(m=>m.source==='ipinfo')),'IPinfo does not intersect an independent geographic provider');
  checks.intersectsGeographicSourceWithoutNativeAsn=true;
  await page.getByRole('radio',{name:'IPv6',exact:true}).check();
  const ipv6=await settled(r=>r.query.family==='ipv6');
  assert(ipv6.results.length && ipv6.results.every(r=>r.family===6),'IPinfo IPv6 ranges failed');
  checks.ipinfoIpv6Filter=true;
  const downloading=page.waitForEvent('download');await page.getByRole('button',{name:'Export JSON'}).click();
  await(await downloading).saveAs('output/playwright/ipinfo-catalog-export.json');
  checks.jsonExportWithIpinfoEvidence=true;
  assert(!errors.length,'Browser errors: '+errors.join('; '));checks.noBrowserExceptions=true;
  return {checkedAt:new Date().toISOString(),checks,ipinfoObservations:ipinfo.total_observations,dbipObservations:dbip.total_observations,ipv6Observations:ipv6.total_observations,readyAsnDatasets:status.sources.filter(s=>s.asn_dataset && s.enabled && s.status==='ready').map(s=>s.id)};
}
