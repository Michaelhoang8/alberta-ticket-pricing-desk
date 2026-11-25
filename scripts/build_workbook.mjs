/** Build the workbook with the Codex bundled @oai/artifact-tool runtime.
 * Set ARTIFACT_NODE_ROOT to the runtime's node directory, then run with its Node.
 * Sources are the checked-in normalized public facts; no network access required.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(import.meta.url);
const modulePath = require.resolve('@oai/artifact-tool', {
  paths: process.env.ARTIFACT_NODE_ROOT ? [process.env.ARTIFACT_NODE_ROOT] : [root],
});
const { Workbook, SpreadsheetFile, FileBlob } = await import(pathToFileURL(modulePath).href);
const events = JSON.parse(await fs.readFile(path.join(root, 'data/processed/events.json'), 'utf8'));
const prices = JSON.parse(await fs.readFile(path.join(root, 'data/processed/primary_prices.json'), 'utf8'));
const manifest = JSON.parse(await fs.readFile(path.join(root, 'data/source_manifest.json'), 'utf8'));
const history = JSON.parse(await fs.readFile(path.join(root, 'data/processed/historical_context.json'), 'utf8'));
const home = events.map((event, i) => ({...event, sourceRow: 18 + i}))
  .filter(event => event.home_team === 'Calgary Roughnecks');
const phases = ['advance', 'game_week', 'game_day'];
if (home.length !== 9 || events.length !== 18 || phases.some(p => !prices.find(v => v.phase === p))) {
  throw new Error('Source coverage changed; review workbook layout before rebuilding.');
}
const isoSerial = value => Math.round((Date.parse(value + 'T00:00:00Z') - Date.UTC(1899, 11, 30)) / 86400000);
const wb = Workbook.create();
const calendar = wb.worksheets.add('Price calendar');
const historical = wb.worksheets.add('Historical context');
const source = wb.worksheets.add('Published sources');
const colors = { ink:'#172432', muted:'#586777', rule:'#D9E0E6', pale:'#F4F6F8', accent:'#B63C28', input:'#FFF1C8', blue:'#174C8C' };
const money = '"C$"0.00';
for (const sheet of [calendar, historical, source]) {
  sheet.showGridLines = false;
  sheet.getRange('A1:H40').format.font = {name:'Arial', size:11, color:colors.ink};
  sheet.getRange('A1:H40').format.rowHeight = 25;
  sheet.getRange('A1:H40').format.verticalAlignment = 'center';
}
calendar.tabColor = colors.accent;
historical.tabColor = '#4C6276';
source.tabColor = '#8B9AA7';
function header(sheet, address) {
  sheet.getRange(address).format = {
    fill: colors.ink,
    font: {name:'Arial', size:11, bold:true, color:'#FFFFFF'},
    horizontalAlignment:'center', verticalAlignment:'center', wrapText:true,
    rowHeight:40,
    borders:{insideVertical:{style:'thin',color:'#FFFFFF'}}
  };
}
function stripe(sheet, start, end, right) {
  for (let r=start;r<=end;r++) {
    if ((r-start)%2 === 0) sheet.getRange(`A${r}:${right}${r}`).format.fill = colors.pale;
  }
  sheet.getRange(`A${end}:${right}${end}`).format.borders = {bottom:{style:'thin',color:colors.rule}};
}

// Original public facts are kept separate from the date-driven review.
for (const [col,width] of Object.entries({A:130,B:190,C:190,D:280,E:230})) source.getRange(`${col}1:${col}40`).format.columnWidthPx=width;
source.getRange('A2').values=[['Published source facts']];
source.getRange('A2').format.font={name:'Arial',size:17,bold:true,color:colors.ink};
source.getRange('A3:E3').format.borders={bottom:{style:'thin',color:colors.accent}};
source.getRange('A4').values=[['Price rules: '+prices[0].source_url]];
source.getRange('A5').values=[['Retrieved '+manifest.retrieved_at_utc+'; 2026–27 season inferred from source navigation.']];
source.getRange('A4:E5').format.font={name:'Arial',size:11,color:colors.muted};
source.getRange('A7:E7').values=[['Phase','Base price / seat','Starts','Eligible sections','Fees and taxes']];
header(source,'A7:E7');
source.getRange('A8:E10').values=phases.map(phase=>{
  const rule=prices.find(r=>r.phase===phase);
  return [phase.replaceAll('_',' '),rule.price_cents/100,
    phase==='advance'?'Before game-week Monday':phase==='game_week'?'Monday of game week':'Game date',
    rule.sections.join(', '),'Excluded'];
});
source.getRange('B8:B10').setNumberFormat(money);
stripe(source,8,10,'E');
source.getRange('A12').values=[['Eligible rows: 9 and above. Prices are published primary base fares, not observed transactions.']];
source.getRange('A13').values=[['Schedule: '+events[0].source_url]];
source.getRange('A14').values=[['Home start times use America/Edmonton. Away timezones and venues are unconfirmed.']];
source.getRange('A15').values=[['No remaining inventory, secondary prices, sales, purchase costs, or realized revenue were observed.']];
source.getRange('A12:E15').format.font={name:'Arial',size:11,color:colors.muted};
source.getRange('A17:E17').values=[['Local date','Home team','Away team','Venue','Start (UTC)']];
header(source,'A17:E17');
source.getRange(`A18:E${17+events.length}`).values=events.map(event=>[
  isoSerial(event.local_date),event.home_team,event.away_team,
  event.venue||'Not confirmed',event.start_utc ? new Date(event.start_utc) : 'Not resolved'
]);
source.getRange(`A18:A${17+events.length}`).setNumberFormat('dd mmm yyyy');
source.getRange(`A18:A${17+events.length}`).format.horizontalAlignment='center';
source.getRange(`E18:E${17+events.length}`).setNumberFormat('dd mmm yyyy hh:mm');
stripe(source,18,17+events.length,'E');

// One editable local review date drives every home-event price and deadline.
for (const [col,width] of Object.entries({A:130,B:205,C:138,D:92,E:135,F:112,G:140,H:112})) calendar.getRange(`${col}1:${col}28`).format.columnWidthPx=width;
calendar.getRange('A2').values=[['Calgary ticket price calendar']];
calendar.getRange('A2').format.font={name:'Arial',size:17,bold:true,color:colors.ink};
calendar.getRange('A3:H3').format.borders={bottom:{style:'thin',color:colors.accent}};
calendar.getRange('A4').values=[['Roughnecks home games, 2026–27. CAD per seat, before fees and taxes.']];
calendar.getRange('A4:H4').format.font={name:'Arial',size:11,color:colors.muted};
calendar.getRange('A6').values=[['Review date']];
calendar.getRange('B6').values=[[isoSerial('2026-11-25')]];
calendar.getRange('B6').setNumberFormat('dd mmm yyyy');
calendar.getRange('B6').format={fill:colors.input,font:{name:'Arial',size:11,bold:true,color:colors.blue}};
calendar.getRange('C6').values=[['Edit amber cell']];
calendar.getRange('C6').format.font={name:'Arial',size:11,color:colors.muted};
calendar.getRange('F6').values=[['Home games']];
calendar.getRange('G6').formulas=[['=COUNT(A9:A17)']];
calendar.getRange('B6').dataValidation={rule:{type:'whole',operator:'between',formula1:isoSerial('2026-01-01'),formula2:isoSerial('2030-12-31')}};
calendar.getRange('A8:H8').values=[['Game date','Opponent','Game-week Monday','Days left','Price phase','Base price','Next change','Next price']];
header(calendar,'A8:H8');
for (const [i,event] of home.entries()) {
  const r=9+i,s=event.sourceRow;
  calendar.getRange(`A${r}:H${r}`).formulas=[[
    `='Published sources'!A${s}`,
    `='Published sources'!C${s}`,
    `=A${r}-WEEKDAY(A${r},2)+1`,
    `=IF(ISNUMBER($B$6),A${r}-INT($B$6),"")`,
    `=IF(NOT(ISNUMBER($B$6)),"Enter date",IF(INT($B$6)>A${r},"Event passed",IF(INT($B$6)=A${r},"Game day",IF(INT($B$6)>=C${r},"Game week","Advance"))))`,
    `=IF(E${r}="Advance",'Published sources'!$B$8,IF(E${r}="Game week",'Published sources'!$B$9,IF(E${r}="Game day",'Published sources'!$B$10,"")))`,
    `=IF(E${r}="Advance",C${r},IF(E${r}="Game week",A${r},""))`,
    `=IF(E${r}="Advance",'Published sources'!$B$9,IF(E${r}="Game week",'Published sources'!$B$10,""))`
  ]];
}
calendar.getRange('A9:A17').setNumberFormat('dd mmm yyyy');
calendar.getRange('C9:C17').setNumberFormat('dd mmm yyyy');
calendar.getRange('G9:G17').setNumberFormat('dd mmm yyyy');
calendar.getRange('D9:D17').setNumberFormat('0');
for(const col of ['A','C','D','G'])calendar.getRange(`${col}9:${col}17`).format.horizontalAlignment='center';
calendar.getRange('F9:F17').setNumberFormat(money);
calendar.getRange('H9:H17').setNumberFormat(money);
calendar.getRange('A9:H17').format.rowHeight=31;
calendar.getRange('F9:F17').format.font={name:'Arial',size:11,bold:true,color:colors.ink};
stripe(calendar,9,17,'H');
calendar.getRange('E9:E17').conditionalFormats.add('containsText',{text:'Game week',format:{fill:'#FFF1C8',font:{bold:true,color:'#814500'}}});
calendar.getRange('E9:E17').conditionalFormats.add('containsText',{text:'Game day',format:{fill:'#FBE0DA',font:{bold:true,color:'#9B2C1F'}}});
calendar.getRange('E9:E17').conditionalFormats.add('containsText',{text:'Enter date',format:{fill:'#FBE0DA',font:{bold:true,color:'#9B2C1F'}}});
calendar.getRange('A20').values=[['Eligible endzone seats']];
calendar.getRange('A20').format.font={name:'Arial',size:11,bold:true,color:colors.ink};
calendar.getRange('A21').values=[['Sections 205, 206, 207, 217, 218, 219, 220, 221. Rows 9 and above.']];
calendar.getRange('A23').values=[['Calendar dates use Calgary local time. Game-week changes begin Monday; game-day pricing takes priority.']];
calendar.getRange('A24').values=[['Published price rules do not confirm seat availability. This workbook does not estimate resale demand.']];
calendar.getRange('A25').values=[['Refresh source facts when schedules or prices change, then rebuild this workbook.']];
calendar.getRange('A21:H25').format.font={name:'Arial',size:11,color:colors.muted};

// Historical reported attendance is context, not paid sales or a demand forecast.
for(const [col,width] of Object.entries({A:165,B:220,C:100,D:100,E:105,F:115,G:100,H:120})) historical.getRange(`${col}1:${col}47`).format.columnWidthPx=width;
historical.getRange('A2').values=[['Historical home attendance']];
historical.getRange('A2').format.font={name:'Arial',size:17,bold:true,color:colors.ink};
historical.getRange('A3:H3').format.borders={bottom:{style:'thin',color:colors.accent}};
historical.getRange('A4').values=[['Calgary Roughnecks, 2024–25 regular season. All nine home games.']];
historical.getRange('A4:H4').format.font={name:'Arial',size:11,color:colors.muted};
historical.getRange('A6:A11').values=[['Home games'],['Home wins'],['Mean attendance'],['Median attendance'],['Lowest attendance'],['Highest attendance']];
historical.getRange('B6:B11').formulas=[['=COUNT(A21:A29)'],['=COUNTIFS(E21:E29,"Win")'],['=AVERAGE(F21:F29)'],['=MEDIAN(F21:F29)'],['=MIN(F21:F29)'],['=MAX(F21:F29)']];
historical.getRange('B6:B11').setNumberFormat('#,##0');
historical.getRange('B6:B11').format.font={name:'Arial',size:11,bold:true,color:colors.ink};
historical.getRange('A20:G20').values=[['Game date','Opponent','CGY goals','Away goals','Result','Attendance','Source page']];
header(historical,'A20:G20');
historical.getRange('A21:G29').values=history.map(h=>[isoSerial(h.local_date),h.away_team,h.home_score,h.away_score,null,h.reported_attendance,h.source_page]);
historical.getRange('E21').formulas=[['=IF(C21>D21,"Win",IF(C21<D21,"Loss","Tie"))']];
historical.getRange('E21:E29').fillDown();
historical.getRange('A21:A29').setNumberFormat('dd mmm yyyy');
historical.getRange('A21:A29').format.horizontalAlignment='center';
historical.getRange('C21:G29').format.horizontalAlignment='center';
historical.getRange('F21:F29').setNumberFormat('#,##0');
stripe(historical,21,29,'G');
historical.getRange('A31').values=[['Source: 2026 NLL Record Book, printed pages 271–272. '+history[0].source_url]];
historical.getRange('A32').values=[['Reported attendance includes no breakdown of paid tickets, revenue, or remaining seats.']];
historical.getRange('A33').values=[['This past-season sample is not current form and is not used to estimate price elasticity.']];
historical.getRange('A31:H33').format.font={name:'Arial',size:11,color:colors.muted};
historical.getRange('A37:B37').values=[['Chart date','Reported attendance']];
historical.getRange('A37:B46').format.font={name:'Arial',size:11,color:colors.muted};
historical.getRange('A38:B38').formulas=[['=TEXT(A21,"dd mmm")','=F21']];
historical.getRange('A38:B46').fillDown();
const chart=historical.charts.add('line',historical.getRange('A37:B46'));
chart.title='Reported attendance';
chart.titleTextStyle.typeface='Arial';
chart.titleTextStyle.fontSize=14;
chart.hasLegend=false;
chart.xAxis={axisType:'textAxis',textStyle:{typeface:'Arial',fontSize:11}};
chart.yAxis={numberFormatCode:'#,##0',numberFormatSourceLinked:false,textStyle:{typeface:'Arial',fontSize:11}};
chart.series.items[0].line={fill:colors.accent,style:'solid',width:2};
chart.setPosition('D6','H18');

const checks=[];
function verify(label, actual, expected) {
  const pass=JSON.stringify(actual)===JSON.stringify(expected);
  checks.push({label,actual,expected,pass});
  if(!pass) throw new Error(`${label}: got ${JSON.stringify(actual)}, expected ${JSON.stringify(expected)}`);
}
wb.recalculate();
verify('All real home events retained',calendar.getRange('G6').values[0][0],9);
verify('First date and Monday',calendar.getRange('A9:C9').values[0],[isoSerial('2026-12-19'),'Colorado Mammoth',isoSerial('2026-12-14')]);
verify('Advance case',calendar.getRange('D9:H9').values[0],[24,'Advance',32,isoSerial('2026-12-14'),36]);
for (const [date,expected] of [
  ['2026-12-13',[6,'Advance',32,isoSerial('2026-12-14'),36]],
  ['2026-12-14',[5,'Game week',36,isoSerial('2026-12-19'),39]],
  ['2026-12-19',[0,'Game day',39,'','']],
  ['2026-12-20',[-1,'Event passed','','','']]
]) {
  calendar.getRange('B6').values=[[isoSerial(date)]];wb.recalculate();
  verify('Boundary '+date,calendar.getRange('D9:H9').values[0],expected);
}
calendar.getRange('B6').values=[['']];wb.recalculate();
verify('Blank date does not become zero',calendar.getRange('D9:H9').values[0],['','Enter date','','','']);
calendar.getRange('B6').values=[['invalid']];wb.recalculate();
verify('Invalid date is visible',calendar.getRange('E9').values[0][0],'Enter date');
calendar.getRange('B6').values=[[isoSerial('2026-11-25')]];wb.recalculate();
verify('Last event formula copied correctly',calendar.getRange('A17:H17').values[0],[isoSerial('2027-04-17'),'San Diego Seals',isoSerial('2027-04-12'),143,'Advance',32,isoSerial('2027-04-12'),36]);
verify('Raw source fares intact',source.getRange('B8:B10').values,[[32],[36],[39]]);
verify('Historical home results',historical.getRange('B6:B11').values,[[9],[3],[12086.333333333334],[11759],[8854],[16443]]);
verify('Historical source total',history.reduce((sum,h)=>sum+h.reported_attendance,0),108777);
verify('Chart has one range-linked series',chart.series.items.length,1);
const inspection=await wb.inspect({kind:'table',range:"'Price calendar'!A6:H17",include:'values,formulas',tableMaxRows:12,tableMaxCols:8,maxChars:6000});
const errors=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:50},summary:'final formula error scan',maxChars:3000});
for(const folder of ['reports','docs/screenshots','tests'])await fs.mkdir(path.join(root,folder),{recursive:true});
for(const [sheetName,range,name] of [['Price calendar','A1:H27','workbook-calendar'],['Historical context','A1:H34','workbook-history'],['Published sources','A1:E37','workbook-sources']]){
  const image=await wb.render({sheetName,range,scale:1.6,format:'png'});
  await fs.writeFile(path.join(root,`docs/screenshots/${name}.png`),new Uint8Array(await image.arrayBuffer()));
}
const file=await SpreadsheetFile.exportXlsx(wb);
await file.save(path.join(root,'reports/ticket-pricing-review.xlsx'));
await fs.rm(path.join(root,'reports/ticket-pricing-review.xlsx.inspect.ndjson'),{force:true});
const reopened=await SpreadsheetFile.importXlsx(await FileBlob.load(path.join(root,'reports/ticket-pricing-review.xlsx')));
reopened.recalculate();
const reopenedCalendar=reopened.worksheets.getItem('Price calendar');
verify('Exported workbook preserves default fare',reopenedCalendar.getRange('F9').values[0][0],32);
reopenedCalendar.getRange('B6').values=[[isoSerial('2026-12-14')]];
reopened.recalculate();
verify('Exported formulas recalculate game-week boundary',reopenedCalendar.getRange('F9').values[0][0],36);
verify('Exported historical linked chart data',reopened.worksheets.getItem('Historical context').getRange('B38:B46').values,history.map(h=>[h.reported_attendance]));
await fs.writeFile(path.join(root,'tests/workbook-validation.json'),JSON.stringify({
  generated_at:new Date().toISOString(),engine:'@oai/artifact-tool',native_excel_executed:false,
  source_retrieved_at:manifest.retrieved_at_utc,checks,
  inspection:inspection.ndjson,formula_error_scan:errors.ndjson,
  screenshots:['docs/screenshots/workbook-calendar.png','docs/screenshots/workbook-history.png','docs/screenshots/workbook-sources.png']
},null,2)+'\n');
console.log(JSON.stringify({workbook:'reports/ticket-pricing-review.xlsx',checks_passed:checks.length,formula_error_scan:errors.ndjson}));
