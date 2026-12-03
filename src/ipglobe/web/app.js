import * as maplibre from './vendor/maplibre-gl.mjs';

maplibre.setWorkerUrl(new URL('./vendor/maplibre-gl-worker.mjs', import.meta.url).href);

const $ = (id) => document.getElementById(id);
const EMPTY = {type: 'FeatureCollection', features: []};
const COLORS = {'dbip-city': '#63c5ff', ipapi: '#b69bff', 'ipgeo-community': '#f1bc71'};
const SHORT_NAMES = {'dbip-city': 'DB-IP', ipapi: 'ipapi.is', 'ipgeo-community': 'ipgeo'};
const number = new Intl.NumberFormat('en-US');
const compact = new Intl.NumberFormat('en-US', {notation: 'compact', maximumFractionDigits: 1});
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const mobile = window.matchMedia('(max-width: 900px)');
export let map = null;
export const state = {lat: -33.4489, lon: -70.6693, radius: 25, family: 'both', asn: null, asnSource: '',
  sources: new Set(), label: 'Santiago, Chile', result: null, status: null, mode: 'offline'};
let marker, popup, queryTimer, placesTimer, queryController, placesController;
let queryVersion = 0, detailedStyle = null, detailedErrors = 0, mapReady = false;
let candidates = [], activeCandidate = -1;
let basemapWarning = '', dataWarning = '';

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, signal) {
  const response = await fetch(path, {signal});
  const body = await response.json();
  if (!response.ok) {
    const message = typeof body.detail === 'string' ? body.detail : 'The query parameters are invalid.';
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return body;
}

function setStatus(text, kind = '') {
  const target = $('query-state');
  target.className = `query-state ${kind}`;
  target.replaceChildren();
  if (kind === 'loading') target.append(element('span', '', 'spinner'));
  target.append(document.createTextNode(text));
}

function notice(text, kind = 'data') {
  if (kind === 'basemap') basemapWarning = text || ''; else dataWarning = text || '';
  $('map-notice').textContent = [basemapWarning, dataWarning].filter(Boolean).join(' ');
  $('map-notice').hidden = !basemapWarning && !dataWarning;
}

function showFilters(open) {
  document.body.classList.toggle('filters-open', open);
  $('filters-toggle').setAttribute('aria-expanded', String(open));
  $('filter-backdrop').hidden = !open;
  $('filters').inert = mobile.matches && !open;
}

function coordinatesLabel() {
  return `${Math.abs(state.lat).toFixed(4)}° ${state.lat < 0 ? 'S' : 'N'}, ${Math.abs(state.lon).toFixed(4)}° ${state.lon < 0 ? 'W' : 'E'}`;
}

function syncControls() {
  $('selected-place').textContent = state.label;
  $('coordinates').textContent = coordinatesLabel();
  $('radius-input').value = Math.round(state.radius * 10) / 10;
  $('radius-slider').value = 100 * Math.log(state.radius / 0.1) / Math.log(20000);
  $('radius-slider').setAttribute('aria-valuetext', `${state.radius.toFixed(1)} kilometers`);
  for (const input of document.querySelectorAll('input[name=family]')) input.checked = input.value === state.family;
  $('asn-input').value = state.asn || '';
  $('clear-asn').hidden = state.asn === null;
  $('asn-source').value = state.asnSource;
  $('asn-source').disabled = state.asn === null || !state.status?.sources.some(s => s.asn_dataset && s.status === 'ready' && s.enabled);
  for (const input of document.querySelectorAll('[data-source]')) input.checked = state.sources.has(input.dataset.source);
}

function updateHash() {
  const params = new URLSearchParams({lat: state.lat.toFixed(6), lon: state.lon.toFixed(6), radius: String(state.radius), family: state.family, place: state.label});
  for (const source of state.sources) params.append('source', source);
  if (state.asn) params.set('asn', state.asn);
  if (state.asn && state.asnSource) params.set('asn_source', state.asnSource);
  if (map) {
    const center = map.getCenter();
    params.set('view_lat', center.lat.toFixed(7)); params.set('view_lon', (((center.lng + 180) % 360 + 360) % 360 - 180).toFixed(7));
    params.set('zoom', map.getZoom().toFixed(5));
  }
  history.replaceState(null, '', `#${params}`);
}

function restoredCamera() {
  const params = new URLSearchParams(location.hash.slice(1));
  if (!['view_lat', 'view_lon', 'zoom'].every(key => params.has(key))) return null;
  const lat = Number(params.get('view_lat')), lon = Number(params.get('view_lon')), zoom = Number(params.get('zoom'));
  if (![lat, lon, zoom].every(Number.isFinite) || Math.abs(lat) > 85.051129 || Math.abs(lon) > 180 || zoom < 0 || zoom > 18) return null;
  return {center: [lon, lat], zoom};
}

export function viewportBounds() {
  const bounds = map.getBounds();
  const wrap = longitude => ((longitude + 180) % 360 + 360) % 360 - 180;
  const world = bounds.getEast() - bounds.getWest() >= 360;
  return {west: world ? -180 : wrap(bounds.getWest()), south: Math.max(-90, bounds.getSouth()),
    east: world ? 180 : wrap(bounds.getEast()), north: Math.min(90, bounds.getNorth())};
}

function restoreHash() {
  const params = new URLSearchParams(location.hash.slice(1));
  if (params.has('lat') && params.has('lon')) {
    const lat = Number(params.get('lat')), lon = Number(params.get('lon'));
    if (Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
      state.lat = lat; state.lon = lon; state.label = params.get('place')?.slice(0, 120) || 'Selected location';
    }
  }
  const radius = Number(params.get('radius'));
  if (radius >= 0.1 && radius <= 2000) state.radius = radius;
  if (['both', 'ipv4', 'ipv6'].includes(params.get('family'))) state.family = params.get('family');
  const asn = Number(params.get('asn'));
  if (Number.isInteger(asn) && asn >= 1 && asn <= 4294967295) state.asn = asn;
  const asnSource = params.get('asn_source');
  if (state.status.sources.some(s => s.id === asnSource && s.asn_dataset && s.status === 'ready' && s.enabled)) state.asnSource = asnSource;
  const available = state.status.sources.filter(s => s.kind === 'geographic' && s.status === 'ready' && s.enabled).map(s => s.id);
  const requested = params.getAll('source');
  state.sources = new Set(requested.length ? available.filter(id => requested.includes(id)) : available);
  $('location-search').value = state.label;
  syncControls();
}

function renderSources() {
  const datasets = state.status.sources.filter(s => s.asn_dataset && s.status === 'ready' && s.enabled);
  for (const source of datasets) {
    const option = element('option', source.name); option.value = source.id; $('asn-source').append(option);
  }
  if (!datasets.length) $('asn-note').textContent = "No ASN datasets are ready. Run 'ipglobe sources update' to enable exact range filtering.";
  syncControls();
  const container = $('source-options'); container.replaceChildren();
  for (const source of state.status.sources.filter(s => s.kind === 'geographic' && !s.reason)) {
    const label = element('label', undefined, 'source-option');
    const input = element('input'); input.type = 'checkbox'; input.dataset.source = source.id;
    input.id = `source-${source.id}`; input.disabled = source.status !== 'ready' || !source.enabled;
    input.checked = state.sources.has(source.id);
    input.addEventListener('change', () => {
      if (input.checked) state.sources.add(source.id); else state.sources.delete(source.id);
      scheduleQuery();
    });
    const dot = element('span', '', 'source-dot'); dot.style.background = COLORS[source.id];
    const name = element('span', source.name, 'source-name');
    const count = element('span', source.status === 'ready' ? '—' : source.status, 'source-count'); count.id = `count-${source.id}`;
    label.append(input, dot, name, count); container.append(label);
  }
  const ready = state.status.sources.filter(s => s.status === 'ready' && s.enabled).length;
  $('data-status').textContent = `${ready} local datasets ready`;
  $('version-label').textContent = `IPGlobe ${state.status.version} · Local engine`;
  const dialog = $('license-sources'); dialog.replaceChildren();
  for (const source of state.status.sources) {
    const article = element('article', undefined, 'license-source');
    const title = element('a', source.name); title.href = source.homepage; title.target = '_blank'; title.rel = 'noreferrer';
    article.append(element('strong')); article.firstChild.append(title);
    article.append(element('small', `${source.status.toUpperCase()} · ${source.license} · ${source.version || 'Not installed'}`));
    if (source.records) article.append(element('p', `${number.format(source.records)} records · ${source.kind}`));
    if (source.upstream.length) article.append(element('p', `Upstream: ${source.upstream.join(', ')}`));
    if (source.reason || source.last_error) article.append(element('p', source.reason || source.last_error));
    article.append(element('p', source.attribution)); dialog.append(article);
  }
}

export function circleGeometry(lat, lon, radius) {
  const angular = radius / 6371.0088, phi = lat * Math.PI / 180, lambda = lon * Math.PI / 180;
  const ring = [];
  for (let i = 0; i <= 128; i++) {
    const bearing = i * Math.PI / 64;
    const latitude = Math.asin(Math.sin(phi) * Math.cos(angular) + Math.cos(phi) * Math.sin(angular) * Math.cos(bearing));
    const longitude = lambda + Math.atan2(Math.sin(bearing) * Math.sin(angular) * Math.cos(phi), Math.cos(angular) - Math.sin(phi) * Math.sin(latitude));
    ring.push([longitude * 180 / Math.PI, latitude * 180 / Math.PI]);
  }
  return {type: 'Feature', geometry: {type: 'Polygon', coordinates: [ring]}, properties: {}};
}

function updateCircle() {
  marker?.setLngLat([state.lon, state.lat]);
  map?.getSource('search-area')?.setData(circleGeometry(state.lat, state.lon, state.radius));
}

function fitSearch() {
  if (!map) return;
  const ring = circleGeometry(state.lat, state.lon, state.radius).geometry.coordinates[0];
  const bounds = new maplibre.LngLatBounds();
  for (const point of ring) bounds.extend(point);
  map.fitBounds(bounds, {padding: {top: 85, bottom: 85, left: 65, right: 65}, maxZoom: 14, duration: reduceMotion ? 0 : 550});
}

function offlineStyle() {
  return {version: 8, glyphs: `${location.origin}/assets/fonts/{fontstack}/{range}.pbf`,
    sources: {countries: {type: 'geojson', data: '/assets/countries.geojson', attribution: '<a href="https://www.naturalearthdata.com/">Natural Earth</a>'}},
    layers: [{id: 'ocean', type: 'background', paint: {'background-color': '#101d2b'}},
      {id: 'land', type: 'fill', source: 'countries', paint: {'fill-color': '#1b2d3b'}},
      {id: 'boundaries', type: 'line', source: 'countries', paint: {'line-color': '#3d5263', 'line-width': .7, 'line-opacity': .65}}]};
}

const countExpression = ['case', ['>=', ['get', 'observations'], 1000000], ['concat', ['number-format', ['/', ['get', 'observations'], 1000000], {'max-fraction-digits': 1}], 'M'], ['>=', ['get', 'observations'], 1000], ['concat', ['number-format', ['/', ['get', 'observations'], 1000], {'max-fraction-digits': 1}], 'k'], ['to-string', ['get', 'observations']]];

function addMapLayers() {
  if (map.getSource('observations')) return;
  map.addSource('search-area', {type: 'geojson', data: circleGeometry(state.lat, state.lon, state.radius)});
  map.addLayer({id: 'radius-fill', type: 'fill', source: 'search-area', paint: {'fill-color': '#59dcc9', 'fill-opacity': .055}});
  map.addLayer({id: 'radius-line', type: 'line', source: 'search-area', paint: {'line-color': '#7adfce', 'line-width': 1.5, 'line-dasharray': [3, 3], 'line-opacity': .85}});
  map.addSource('observations', {type: 'geojson', data: state.result?.map || EMPTY, cluster: true, clusterRadius: 45, clusterMaxZoom: 16,
    clusterProperties: {observations: ['+', ['get', 'observations']], locations: ['+', ['get', 'locations']]},
    attribution: '<a href="https://db-ip.com">IP Geolocation by DB-IP</a> · <a href="https://ipapi.is">ipapi.is</a> · <a href="https://github.com/whois-api-llc/ipgeo-community">ipgeo</a>'});
  map.addLayer({id: 'clusters', type: 'circle', source: 'observations', filter: ['has', 'point_count'], paint: {'circle-color': '#53ccbc', 'circle-opacity': .94, 'circle-stroke-color': '#b6fff1', 'circle-stroke-width': 1.2, 'circle-radius': ['step', ['get', 'observations'], 20, 100, 25, 1000, 31, 10000, 37]}});
  map.addLayer({id: 'points', type: 'circle', source: 'observations', filter: ['!', ['has', 'point_count']], paint: {'circle-color': ['match', ['get', 'source'], 'dbip-city', COLORS['dbip-city'], 'ipapi', COLORS.ipapi, COLORS['ipgeo-community']], 'circle-radius': ['step', ['get', 'observations'], 8, 10, 13, 100, 18, 1000, 24], 'circle-stroke-color': '#e1f2f5', 'circle-stroke-width': 1, 'circle-opacity': .9}});
  map.addLayer({id: 'point-counts', type: 'symbol', source: 'observations', filter: ['all', ['!', ['has', 'point_count']], ['>=', ['get', 'observations'], 10]], layout: {'text-field': countExpression, 'text-font': ['Noto Sans Regular'], 'text-size': 10, 'text-allow-overlap': true}, paint: {'text-color': '#102330'}});
  map.addLayer({id: 'cluster-counts', type: 'symbol', source: 'observations', filter: ['has', 'point_count'], layout: {'text-field': countExpression, 'text-font': ['Noto Sans Regular'], 'text-size': 12, 'text-allow-overlap': true}, paint: {'text-color': '#102330'}});
  map.addSource('selected-range', {type: 'geojson', data: EMPTY});
  map.addLayer({id: 'selected-range', type: 'circle', source: 'selected-range', paint: {'circle-radius': 18, 'circle-color': 'transparent', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2.5}});
}

function popupAt(coordinates, properties, row) {
  popup?.remove();
  const content = element('div');
  content.append(element('strong', properties.city || 'Network observations', 'popup-heading'));
  if (row) content.append(element('p', `${row.start_ip} – ${row.end_ip}`, 'popup-detail'));
  const count = element('p', undefined, 'popup-detail'); count.append(element('strong', number.format(properties.observations || 1)), document.createTextNode(` ${state.result?.count_unit || 'range observations'}`)); content.append(count);
  content.append(element('p', `${SHORT_NAMES[properties.source] || properties.source} · ${properties.country || 'Multiple countries'}`, 'popup-detail'));
  if (properties.locations > 1) content.append(element('p', `${number.format(properties.locations)} source locations grouped for display`, 'popup-detail'));
  if (row?.asn) content.append(element('p', `AS${row.asn} · ${row.asn_basis}`, 'popup-detail'));
  if (row?.asn_matches?.length) {
    content.append(element('p', `Supported by: ${[...new Set(row.asn_matches.map(s => s.name))].join(', ')}`, 'popup-detail'));
    if (row.native_asn) content.append(element('p', `Geographic provider's native ASN: AS${row.native_asn}`, 'popup-detail'));
    const details = element('details', undefined, 'popup-evidence');
    details.append(element('summary', 'Range boundaries & provenance'));
    details.append(element('p', `Geographic range: ${row.geographic_start_ip} – ${row.geographic_end_ip}`, 'popup-detail'));
    for (const match of row.asn_matches) details.append(element('p', `${match.name} · ${match.version} · AS${match.asn}\n${match.start_ip} – ${match.end_ip}\n${match.license} · Snapshot ${match.snapshot.slice(0, 12)}`, 'popup-detail'));
    content.append(details);
  }
  content.append(element('p', 'Approximate provider coordinates', 'popup-detail'));
  const button = element('button', 'Explore this area', 'popup-button');
  button.addEventListener('click', () => { selectCenter(coordinates[1], coordinates[0], properties.city || 'Selected area', true); state.radius = Math.max(.1, Math.round(state.radius * 5) / 10); syncControls(); updateCircle(); fitSearch(); scheduleQuery(); });
  content.append(button);
  popup = new maplibre.Popup({maxWidth: '320px', offset: 16}).setLngLat(coordinates).setDOMContent(content).addTo(map);
}

function clearResults(keepMap = false) {
  state.result = null;
  if (!keepMap) {
    popup?.remove();
    map?.getSource('observations')?.setData(EMPTY);
    map?.getSource('selected-range')?.setData(EMPTY);
  }
  $('observation-count').textContent = '—'; $('location-count').textContent = '—'; $('result-count').textContent = '0';
  $('count-unit').textContent = state.asn ? 'matched range segments' : 'range observations';
  $('count-note').textContent = state.asn ? 'Ranges are clipped to geographic and ASN boundaries.' : 'Overlapping geographic observations are counted separately.';
  $('export-json').disabled = true; $('copy-command').disabled = true;
  $('range-rows').replaceChildren(); $('ranges-table').hidden = true; $('empty-state').hidden = false;
  for (const source of state.status?.sources || []) {const count = $(`count-${source.id}`); if (count && source.status === 'ready') count.textContent = '—';}
  $('empty-state').textContent = 'Updating the selected area…';
  $('results-caption').textContent = 'Updating';
  $('summary-caption').textContent = 'Updating the visible area';
}

function invalidateInput(message) {
  queryVersion++; queryController?.abort(); clearTimeout(queryTimer);
  clearResults(); setStatus(message, 'error');
  $('empty-state').textContent = message; $('results-caption').textContent = 'Check the search controls';
}

function controlError() {
  const radius = Number($('radius-input').value);
  if (!Number.isFinite(radius) || radius < .1 || radius > 2000) return 'Choose a radius from 0.1 to 2,000 km.';
  const asn = $('asn-input').value.trim().replace(/^AS/i, '');
  if (asn && (!/^\d+$/.test(asn) || Number(asn) < 1 || Number(asn) > 4294967295)) return 'Enter an ASN from 1 to 4294967295.';
  return null;
}

function scheduleQuery(delay = 250, viewportOnly = false) {
  const error = controlError();
  if (error) {invalidateInput(error); return;}
  queryVersion++; queryController?.abort(); clearTimeout(queryTimer);
  clearResults(viewportOnly); updateCircle();
  if (!state.sources.size) {
    setStatus('Select at least one geographic source.', 'error');
    $('empty-state').textContent = 'Select a source to see matching ranges.';
    $('results-caption').textContent = 'No sources selected';
    return;
  }
  setStatus('Updating visible results', 'loading');
  if (!mapReady) return;
  const version = queryVersion;
  queryTimer = setTimeout(() => runQuery(version), delay);
}

async function runQuery(version) {
  if (!map || version !== queryVersion) return;
  // Resize can emit moveend before camera handlers clear their moving flags.
  // Keep the scheduled update instead of waiting for another moveend event.
  if (map.isMoving()) {queryTimer = setTimeout(() => runQuery(version), 100); return;}
  queryController = new AbortController();
  const signal = queryController.signal;
  const params = new URLSearchParams({lat: state.lat, lon: state.lon, radius_km: state.radius, family: state.family, limit: '200'});
  for (const [key, value] of Object.entries(viewportBounds())) params.set(key, value);
  for (const source of state.sources) params.append('source', source);
  if (state.asn) params.set('asn', state.asn);
  if (state.asn && state.asnSource) params.set('asn_source', state.asnSource);
  try {
    let result;
    const deadline = Date.now() + 30000;
    for (let retry = 0; ; retry++) {
      try { result = await api(`/api/search?${params}`, signal); break; }
      catch (error) {
        if (error.status !== 429 || Date.now() >= deadline) throw error;
        setStatus('Waiting for the current local query', 'loading');
        await new Promise(resolve => setTimeout(resolve, Math.min(250 * 2 ** retry, 1000)));
        if (signal.aborted || version !== queryVersion) return;
      }
    }
    if (version !== queryVersion || signal.aborted) return;
    state.result = result;
    map.getSource('observations')?.setData(result.map);
    renderResults(result); updateHash();
    setStatus(result.total_observations ? 'Showing results in the visible area' : 'No matches in the visible area', result.total_observations ? 'success' : '');
  } catch (error) {
    if (error.name === 'AbortError' || version !== queryVersion) return;
    clearResults(); setStatus(error.message, 'error'); $('empty-state').textContent = error.message; $('results-caption').textContent = 'Query unavailable';
  }
}

function renderResults(result) {
  $('observation-count').textContent = number.format(result.total_observations);
  $('count-unit').textContent = result.count_unit;
  $('count-note').textContent = result.asn_filter ? `${number.format(result.total_geographic_observations)} original geographic observations · ASN agreement adds evidence, not duplicate segments.` : 'Overlapping geographic observations are counted separately.';
  $('count-note').title = $('count-note').textContent;
  $('location-count').textContent = number.format(result.map.total_locations);
  $('summary-caption').textContent = `Visible within ${state.radius.toLocaleString('en-US', {maximumFractionDigits: 1})} km · ${state.family === 'both' ? 'IPv4 + IPv6' : state.family.toUpperCase()}`;
  $('result-count').textContent = number.format(result.total_observations);
  $('results-caption').textContent = result.truncated ? `First ${result.returned} of ${number.format(result.total_observations)} visible matches` : `${result.returned} visible matching ranges`;
  $('export-json').disabled = false; $('copy-command').disabled = false;
  $('empty-state').hidden = result.results.length > 0; $('ranges-table').hidden = !result.results.length;
  $('empty-state').textContent = state.asn ? 'No matching ASN intervals in the visible area. Zoom out, fit the search area, or change the filters.' : 'No matches in the visible area within the search radius. Zoom out or fit the search area.';
  $('range-rows').replaceChildren();
  for (const row of result.results) {
    const tr = element('tr', undefined, 'range-row'); tr.tabIndex = 0;
    tr.append(element('td', `${row.start_ip} – ${row.end_ip}`));
    const provider = element('td'); const badge = element('span', SHORT_NAMES[row.source], 'source-badge'); badge.style.color = COLORS[row.source]; provider.append(badge); tr.append(provider);
    tr.append(element('td', row.city), element('td', `${row.distance_km.toFixed(2)} km`), element('td', row.asn ? `AS${row.asn}` : '—'));
    tr.lastChild.title = row.asn_matches.length ? `Range intersection · ${[...new Set(row.asn_matches.map(s => s.name))].join(', ')}` : 'Geographic provider’s native ASN';
    const inspect = () => {
      for (const item of document.querySelectorAll('.range-row.selected')) item.classList.remove('selected');
      tr.classList.add('selected');
      map.getSource('selected-range')?.setData({type: 'Feature', geometry: {type: 'Point', coordinates: [row.longitude, row.latitude]}, properties: {}});
      map.easeTo({center: [row.longitude, row.latitude], zoom: Math.max(map.getZoom(), 11), duration: reduceMotion ? 0 : 500});
      popupAt([row.longitude, row.latitude], {source: row.source, city: row.city, country: row.country, observations: 1}, row);
    };
    tr.addEventListener('click', inspect); tr.addEventListener('keydown', e => {if (e.key === 'Enter') inspect();});
    $('range-rows').append(tr);
  }
  for (const source of state.status.sources) {
    const count = $(`count-${source.id}`);
    if (count && source.status === 'ready') count.textContent = compact.format(result.map.source_counts[source.id] || 0);
  }
  const warnings = [];
  if (result.map.grid_degrees) warnings.push('Dense areas are grouped into bounded display cells. All observation counts are preserved; narrow the radius for individual source locations.');
  if (result.unavailable_sources.length) warnings.push(`${result.unavailable_sources.length} enabled dataset(s) need attention. Open Data & licenses for details.`);
  notice(warnings.join(' '));
}

function selectCenter(lat, lon, label, skipQuery = false) {
  state.lat = lat; state.lon = lon >= -180 && lon <= 180 ? lon : ((lon + 180) % 360 + 360) % 360 - 180; state.label = label;
  $('location-search').value = label; hideSuggestions(); syncControls(); updateCircle();
  popup?.remove();
  if (!skipQuery) {fitSearch(); scheduleQuery();}
}

function hideSuggestions() {
  $('place-suggestions').hidden = true; $('location-search').setAttribute('aria-expanded', 'false');
  $('location-search').removeAttribute('aria-activedescendant'); activeCandidate = -1;
}

function coordinateInput(text) {
  const match = text.match(/^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$/);
  if (!match) return null;
  const lat = Number(match[1]), lon = Number(match[2]);
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180) throw new Error('Latitude must be -90..90 and longitude -180..180.');
  return [lat, lon];
}

async function findPlaces(submit = false) {
  const text = $('location-search').value.trim();
  if (text.length < 2) {hideSuggestions(); return;}
  try {
    const coordinate = coordinateInput(text);
    if (coordinate) {if (submit) selectCenter(...coordinate, 'Selected coordinates'); else hideSuggestions(); return;}
    placesController?.abort(); placesController = new AbortController();
    const response = await api(`/api/places?q=${encodeURIComponent(text)}`, placesController.signal);
    if ($('location-search').value.trim() !== text) return;
    candidates = response.places;
    if (submit && candidates.length === 1) {const p = candidates[0]; selectCenter(p.latitude, p.longitude, `${p.name}, ${p.country}`); return;}
    const list = $('place-suggestions'); list.replaceChildren(); activeCandidate = -1;
    if (!candidates.length) list.append(element('li', 'No city found. Try a country code or latitude, longitude.', 'suggestion-empty'));
    candidates.forEach((place, index) => {
      const li = element('li'); li.setAttribute('role', 'option'); li.id = `place-${place.id}`;
      const button = element('button'); button.type = 'button';
      const title = element('span', place.name); title.append(element('small', `${place.latitude.toFixed(3)}, ${place.longitude.toFixed(3)}`));
      button.append(title, element('span', place.country, 'suggestion-country'));
      button.addEventListener('click', () => selectCenter(place.latitude, place.longitude, `${place.name}, ${place.country}`));
      button.dataset.index = index; li.append(button); list.append(li);
    });
    list.hidden = false; $('location-search').setAttribute('aria-expanded', 'true');
  } catch (error) {
    if (error.name !== 'AbortError') {hideSuggestions(); setStatus(error.message, 'error');}
  }
}

async function changeBasemap(mode) {
  if (!map) return;
  if (mode === 'detailed' && !state.status.basemap_url) return;
  try {
    if (mode === 'detailed' && !detailedStyle) {
      const response = await fetch(state.status.basemap_url, {signal: AbortSignal.timeout(10000)});
      if (!response.ok) throw new Error('Street basemap is unavailable. The local basemap is still ready.');
      detailedStyle = await response.json();
    }
    state.mode = mode; detailedErrors = 0;
    map.setStyle(mode === 'detailed' ? detailedStyle : offlineStyle());
    $('basemap-toggle').textContent = mode === 'detailed' ? 'Local basemap' : 'Street basemap';
    $('basemap-toggle').title = mode === 'detailed' ? 'Switch to bundled offline geography' : 'Load detailed OpenFreeMap cartography';
  } catch (error) {notice(error.message || 'Street basemap unavailable. Local geography remains available.', 'basemap');}
}

function connectEvents() {
  $('search-form').addEventListener('submit', e => {e.preventDefault(); clearTimeout(placesTimer); if (activeCandidate >= 0 && candidates[activeCandidate]) {const p = candidates[activeCandidate]; selectCenter(p.latitude, p.longitude, `${p.name}, ${p.country}`);} else findPlaces(true);});
  $('location-search').addEventListener('input', () => {clearTimeout(placesTimer); placesController?.abort(); placesTimer = setTimeout(() => findPlaces(), 250);});
  $('location-search').addEventListener('keydown', e => {
    if (e.key === 'Escape') hideSuggestions();
    if (['ArrowDown', 'ArrowUp'].includes(e.key) && !$('place-suggestions').hidden && candidates.length) {
      e.preventDefault(); activeCandidate = (activeCandidate + (e.key === 'ArrowDown' ? 1 : -1) + candidates.length) % candidates.length;
      const place = candidates[activeCandidate]; $('location-search').setAttribute('aria-activedescendant', `place-${place.id}`);
      for (const li of $('place-suggestions').children) li.setAttribute('aria-selected', String(li.id === `place-${place.id}`));
    }
  });
  document.addEventListener('click', e => {if (!$('search-form').contains(e.target)) hideSuggestions();});
  $('radius-slider').addEventListener('input', e => {state.radius = Math.max(.1, Math.min(2000, Math.round(.1 * Math.pow(20000, Number(e.target.value) / 100) * 10) / 10)); syncControls(); scheduleQuery(350);});
  $('radius-input').addEventListener('input', e => {const value = Number(e.target.value); if (!Number.isFinite(value) || value < .1 || value > 2000) {invalidateInput('Choose a radius from 0.1 to 2,000 km.'); return;} state.radius = value; syncControls(); scheduleQuery(350);});
  for (const input of document.querySelectorAll('input[name=family]')) input.addEventListener('change', () => {state.family = input.value; scheduleQuery();});
  $('asn-input').addEventListener('input', e => {
    const text = e.target.value.trim().replace(/^AS/i, '');
    if (text && (!/^\d+$/.test(text) || Number(text) < 1 || Number(text) > 4294967295)) {invalidateInput('Enter an ASN from 1 to 4294967295.'); return;}
    state.asn = text ? Number(text) : null; syncControls(); scheduleQuery(400);
  });
  $('asn-source').addEventListener('change', e => {state.asnSource = e.target.value; scheduleQuery();});
  $('clear-asn').addEventListener('click', () => {state.asn = null; syncControls(); scheduleQuery();});
  $('reset-filters').addEventListener('click', () => {state.family = 'both'; state.asn = null; state.asnSource = ''; state.sources = new Set(state.status.sources.filter(s => s.kind === 'geographic' && s.status === 'ready' && s.enabled).map(s => s.id)); syncControls(); scheduleQuery();});
  $('fit-search').addEventListener('click', fitSearch);
  $('basemap-toggle').addEventListener('click', () => changeBasemap(state.mode === 'detailed' ? 'offline' : 'detailed'));
  $('licenses-button').addEventListener('click', () => $('licenses-dialog').showModal());
  $('licenses-close').addEventListener('click', () => $('licenses-dialog').close());
  $('licenses-dialog').addEventListener('click', e => {if (e.target === $('licenses-dialog')) $('licenses-dialog').close();});
  $('filters-toggle').addEventListener('click', () => showFilters(!document.body.classList.contains('filters-open')));
  $('filters-close').addEventListener('click', () => showFilters(false)); $('filter-backdrop').addEventListener('click', () => showFilters(false));
  mobile.addEventListener('change', () => {showFilters(false); map?.resize();}); showFilters(false);
  document.addEventListener('keydown', e => {if (e.key === 'Escape') {hideSuggestions(); showFilters(false);}});
  $('results-toggle').addEventListener('click', () => {const open = $('results-toggle').getAttribute('aria-expanded') !== 'true'; $('results-toggle').setAttribute('aria-expanded', String(open)); $('results-body').hidden = !open; map?.resize();});
  $('export-json').addEventListener('click', () => {if (!state.result) return; const url = URL.createObjectURL(new Blob([JSON.stringify(state.result, null, 2)], {type: 'application/json'})); const link = element('a'); link.href = url; link.download = `ipglobe-${state.lat.toFixed(3)}-${state.lon.toFixed(3)}.json`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);});
  $('copy-command').addEventListener('click', async () => {
    let command = `ipglobe${state.status.offline ? ' --offline' : ''} near --lat ${state.result.query.latitude} --lon ${state.result.query.longitude} --radius ${state.result.query.radius_km}km --family ${state.result.query.family}`;
    const bounds = state.result.query.bounds;
    command += ` --bounds=${bounds.west},${bounds.south},${bounds.east},${bounds.north}`;
    for (const source of state.sources) command += ` --source ${source}`;
    if (state.asn) command += ` --asn ${state.asn}`;
    if (state.asn && state.asnSource) command += ` --asn-source ${state.asnSource}`;
    command += ' --limit 200 --format json';
    try {await navigator.clipboard.writeText(command); $('copy-feedback').textContent = 'Command copied';}
    catch { $('copy-feedback').textContent = command; }
    setTimeout(() => {$('copy-feedback').textContent = '';}, 5000);
  });
}

async function init() {
  connectEvents();
  try {
    state.status = await api('/api/status'); restoreHash(); renderSources();
    const camera = restoredCamera();
    map = new maplibre.Map({container: 'map', style: offlineStyle(), center: [state.lon, state.lat], zoom: 8, ...camera, attributionControl: false, maxZoom: 18,
      dragRotate: false, pitchWithRotate: false, touchPitch: false, maxPitch: 0});
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibre.NavigationControl({showCompass: false}), 'top-right');
    map.addControl(new maplibre.ScaleControl({unit: 'metric'}), 'bottom-left');
    map.addControl(new maplibre.AttributionControl({compact: true}), 'bottom-right');
    const pin = element('div', '', 'center-pin'); pin.setAttribute('aria-label', 'Drag search center');
    marker = new maplibre.Marker({element: pin, draggable: true}).setLngLat([state.lon, state.lat]).addTo(map);
    marker.on('drag', () => {const position = marker.getLngLat(); state.lat = position.lat; state.lon = position.lng; updateCircle();});
    marker.on('dragend', () => {const position = marker.getLngLat(); selectCenter(position.lat, position.lng, 'Selected location');});
    map.on('style.load', addMapLayers);
    map.on('movestart', () => {
      if (!mapReady || controlError()) return;
      queryVersion++; queryController?.abort(); clearTimeout(queryTimer);
      clearResults(true); setStatus('Updating visible results', 'loading');
    });
    map.on('moveend', () => {if (mapReady) scheduleQuery(150, true);});
    map.once('load', () => {
      mapReady = true; if (!camera) fitSearch();
      if (!map.isMoving()) scheduleQuery(0);
      if (state.status.basemap_url) changeBasemap('detailed'); else {$('basemap-toggle').textContent = 'Offline basemap'; $('basemap-toggle').disabled = true;}
    });
    map.on('error', event => {
      if (state.mode === 'detailed' && ++detailedErrors >= 3) {notice('Detailed cartography is unavailable. Switched to the bundled local basemap.', 'basemap'); changeBasemap('offline');}
      else if (state.mode === 'offline') notice('Some map graphics could not load. The range table remains available.', 'basemap');
      console.warn('Map resource:', event.error?.message || event.error);
    });
    map.on('click', async e => {
      const layers = ['clusters', 'points'].filter(id => map.getLayer(id));
      const features = layers.length ? map.queryRenderedFeatures(e.point, {layers}) : [];
      if (features.length) {
        const feature = features[0];
        if (feature.properties.cluster) {const expansion = await map.getSource('observations').getClusterExpansionZoom(feature.properties.cluster_id); const zoom = Math.min(map.getMaxZoom(), Math.max(expansion, map.getZoom() + 1)); map.easeTo({center: feature.geometry.coordinates, zoom, duration: reduceMotion ? 0 : 500});}
        else popupAt(feature.geometry.coordinates, feature.properties);
      } else if (!e.originalEvent.target.closest('.maplibregl-marker')) selectCenter(e.lngLat.lat, e.lngLat.lng, 'Selected location');
    });
    map.on('mousemove', e => {const layers = ['clusters', 'points'].filter(id => map.getLayer(id)); map.getCanvas().style.cursor = layers.length && map.queryRenderedFeatures(e.point, {layers}).length ? 'pointer' : '';});
  } catch (error) {setStatus(error.message || 'The map could not start. Check WebGL support and local data.', 'error'); $('empty-state').textContent = 'The local map could not start. Check the connection and reload.';}
}

init();
