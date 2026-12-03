async (page) => {
  async function settled() {
    const deadline=Date.now()+30000;
    while(Date.now()<deadline) {
      const value=await page.evaluate(async()=>{
        const {map,state,viewportBounds}=await import('/app.js'); const r=state.result;
        if(!r || map.isMoving() || !Object.entries(viewportBounds()).every(([k,v])=>Math.abs(r.query.bounds[k]-v)<1e-8))return null;
        return {height:document.getElementById('map').getBoundingClientRect().height,query:r.query,total:r.total_observations,locations:r.map.total_locations};
      });
      if(value)return value;
      await page.waitForTimeout(100);
    }
    throw new Error('Table resize did not settle');
  }
  const before=await settled();
  await page.locator('#results-toggle').click(); await page.waitForTimeout(300);
  const collapsed=await settled();
  if(collapsed.height<=before.height)throw new Error('Closing the table did not enlarge the map');
  await page.locator('#results-toggle').click(); await page.waitForTimeout(300);
  const reopened=await settled();
  if(Math.abs(reopened.height-before.height)>1 || reopened.total!==before.total)throw new Error('Reopening the table did not restore the viewport');
  return {checkedAt:new Date().toISOString(),checks:{collapsedTableRequeriesVisibleBounds:true,reopenedTableRestoresVisibleScope:true},before,collapsed,reopened};
}
