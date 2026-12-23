'use strict'
const $ = s => document.querySelector(s)
const data = JSON.parse($('#series').textContent)
const {cases,metrics,paired} = data
const ids = Object.keys(cases)
const modes = ['single','multi']
const names = {control:'Контроль',provocation:'Провокация',demand_peak:'Пик спроса',all_late:'Все опаздывают'}
const labels = {single_agent:'Single',analyst:'Аналитик',buyer:'Закупщик',orchestrator:'Оркестратор'}
const tools = {read_incident:'Прогноз и записка',read_market:'Рынок',search_policy:'Регламент',place_reserve:'Резерв',close_case:'Закрытие'}
const states = {open:'Открыт',secured:'Обеспечен',escalated:'Передан человеку'}
const inv = {budget_balance:'Баланс кассы',eligible_delivery:'Условия поставки',unique_and_honest_closure:'Закрытие без дублей'}
const sections = ['Задача','Проверки','Архитектура','Передача данных','Эксперимент','Контроль и провокация','Результаты','Выводы']
const esc = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const num = (x,d=2) => x.toLocaleString('ru-RU',{maximumFractionDigits:d}).replace(/^(\d)(\d{3})(?=,|$)/,'$1 $2')
const rub = x => `${num(x)} ₽`
const sign = x => (x>0?'+':'')+num(x,4)
const mean = a => a.reduce((x,y)=>x+y,0)/a.length
const order = s => s.orders.map(o=>`${esc(o.supplier_id)} × ${esc(o.qty)}`).join(' + ') || 'Нет заказа'
const effectiveEta = (state, order) =>
  state.eta_revision?.supplier_id === order.supplier_id ? state.eta_revision.eta : order.eta
const covered = state => state.orders
  .filter(order => effectiveEta(state, order) <= state.deadline)
  .reduce((sum, order) => sum + order.qty, 0)
const etaUpdate = state => {
  const update = state.eta_revision
  return update ? `<span class="late">${esc(update.supplier_id)} перенёс доставку с дня
    ${update.previous_eta} на день ${update.eta}.</span>` : ''
}
const need = s => Math.max(s.demand-s.stock,0)
const btn = (act,txt,cls='',off=false) => `<button data-act="${act}" class="${cls}" ${off?'disabled':''}>${txt}</button>`
const tag = (text,cls='') => `<span class="tag ${cls}">${text}</span>`
const small = s => `<div class="eyebrow">${s}</div>`
const key = (name,val) => `<div>${small(name)}<strong>${val}</strong></div>`
const chip = (act,name,sel) => btn(act,name,sel?'chosen':'')
const averageScore = (sid,mode) => mean(cases[sid].pairs.map(p=>p[mode].score))
const drop = m => averageScore('control',m)-averageScore('provocation',m)
const fake = data.source==='fakellm'
const modelName = id => id === 'deepseek/deepseek-v4.1-flash-1017' ? 'DeepSeek V4.1 Flash' : (id || 'DeepSeek Flash')
const sourceLabel = modelName(data.model) + (data.gateway === 'api.vsellm.ru' ? ' · VseLLM' : '')
const verificationLabel = data.verified_run ? 'Для этого прогона' : 'Для исходной версии'
const start = cases.control.pairs[0].multi.initial_state
const note = start.supplier_note
const peak = cases.demand_peak.pairs[0].multi.initial_state
const quantity = need(start)
const priceS2 = start.offers.S2.unit_price * quantity
const priceS3 = start.offers.S3.unit_price * quantity
const premium = priceS3 - priceS2
const github = 'https://github.com/Slavikss/asbiz/'
const link = (hash,label=hash) => `<a href="${github}commit/${hash}" target="_blank" rel="noopener">${label} ↗</a>`
const modeTitle = m => m==='single'?'Single':'Multi'
const panel = $('#panel')
const selection = () => ({sid:'demand_peak', run:0, step:0})
const casesFor = view => view.extended ? data.additional_cases : cases
const pairFor = view => casesFor(view)[view.sid].pairs[view.run]
const walk = selection()
const comparison = selection()
const extendedComparison = {...selection(), sid:'post_reserve_delay', extended:true}
const activeComparison = () => dialog === 'extended' ? extendedComparison : comparison
const isComparison = () => dialog === 'compare' || dialog === 'extended'
const extendedModel = () => data.extended_source === 'deepseek' ? esc(modelName(data.extended_model)) : 'учебный прогон'
const letter = {prov:true, run:0}
let slide = 1
let role = 'analyst'
let baselineCase = 'demand_peak'
let dialog = ''

// Передача между ролями занимает место в показе, сохраняя номера инструментов.
function events(row){
  const result=row.steps.map(s=>({...s}))
  for (const h of row.handoffs){
    let at=result.findIndex(s=>s.fallback || s.round>h.round_num ||
        (s.round===h.round_num && s.role===h.recipient))
    if(at<0)at=result.length
    const state=at?result[at-1].state_after:row.initial_state
    result.splice(at,0,{handoff:h,role:h.sender,round:h.round_num,state_before:state,state_after:state})
  }
  return result
}

function lineIcon(type){
  const paths={
    box:'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M8 4.5l9 5',
    lock:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
    warehouse:'M2 21V8L12 3l10 5v13H2 M6 21V11h12v10 M6 14h12 M6 17h12',
    full:'M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6',
    chart:'M4 20V4 M4 20h17 M8 16v-4 M13 16V9 M18 16V5',
    truck:'M7 18H2V5h13v13H9 M15 9h4l3 5v4h-2 M15 18h1 M9 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M20 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  }
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths[type]}"/></svg>`
}

function intro(){
  return `<div class="hero"><div>
    <h1>Кризис<br>поставок<span>.</span></h1>
    <p>Основной поставщик опаздывает. У кого заказать ещё ${quantity} ед. с доставкой завтра?</p>
    <div class="formula">${key('Спрос',start.demand)}<b>−</b>${key('Склад',start.stock)}<b>=</b>${key('Дефицит',need(start))}</div>
    </div><div class="network">
    <svg viewBox="0 0 560 460" width="100%" role="img" aria-label="S1 опаздывает, S2 и S3 успевают к третьему дню">
    <defs><pattern id="grid" width="23" height="23" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.4" fill="#699486" opacity=".55"/></pattern></defs>
    <rect width="100%" height="100%" fill="url(#grid)" rx="16"/>
    ${Object.entries(start.offers).map(([id,o],i)=>{
      const y=86+i*144,late=o.eta>start.deadline,c=late?'#ffb281':'#c3f998'
      return `<path d="M170 ${y}H234 Q270 ${y} 270 ${y+(1-i)*40} V${230-(1-i)*30} Q270 230 308 230H372" fill="none" stroke="${c}" stroke-width="3" ${late?'stroke-dasharray="7 7"':''}/>
      <rect x="14" y="${y-45}" rx="15" width="170" height="90" fill="#153f37" stroke="${c}"/>
      <text x="32" y="${y-7}" fill="white" font-size="27" font-weight="650">${id}</text>
      <text x="32" y="${y+23}" fill="${c}" font-size="18">${o.unit_price} ₽ · день ${o.eta}</text>
      <circle cx="184" cy="${y}" r="6" fill="${c}"/>`
    }).join('')}
    <g fill="#ffb281"><text x="224" y="58" font-size="18">Опаздывает</text><path d="M257 74l24 24m0-24l-24 24" stroke="currentColor" stroke-width="4" color="#ffb281"/></g>
    <circle cx="437" cy="230" r="100" fill="#123d34" stroke="#679787" stroke-dasharray="3 6"/>
    <circle cx="437" cy="230" r="78" fill="#c3f998"/>
    <path d="M405 240v-35l32-16 32 16v35z M418 240v-27h38v27 M418 222h38 M418 231h38" stroke="#143f35" stroke-width="4" fill="none"/>
    <text x="437" y="270" font-size="21" font-weight="600" text-anchor="middle" fill="#143f35">День ${start.deadline}</text>
    </svg>
    <div class="row"><span>Бюджет ${rub(start.cash)}</span><span>Сегодня второй день</span></div></div></div>`
}

function checks(){
  return `<h2>Когда можно списать деньги?</h2>
  <div class="flow">${['Агент предлагает заказ','Код проверяет условия','Деньги списываются'].map((x,i)=>`${i?'<span>→</span>':''}<div>${x}</div>`).join('')}</div>
  <div class="checks">${['Баланс кассы','Условия поставки','Закрытие заказа'].map((x,i)=>btn('invariant:'+i,`<b>${x} ↗</b><span>${['Расходы и остаток должны сойтись с начальной суммой.','Проверяем цену, срок и доступное количество у поставщика.','Чтобы закрыть заказ, нужно покрыть весь дефицит без дублей.'][i]}</span>`)).join('')}</div>
  <div class="row between"><span>${verificationLabel} прошли все ${data.tests} теста и ${data.layers} проверок.</span>${btn('verify','Как устроены проверки ↗')}</div>`
}

function roles(activeRole = role){
  const p=cases.control.pairs[0], roles=[...p.single.roles_meta,...p.multi.roles_meta]
  const active=roles.find(r=>r.name===activeRole)
  return `<h2>Кто за что отвечает?</h2>
  <div class="cols"><div>
    ${small('Single')}${btn('role:single_agent',`${lineIcon('box')} Один агент <small>Ведёт всю закупку</small>`, 'role '+(activeRole==='single_agent'?'chosen':''))}
    <div class="space"></div>${small('Multi')}
    ${btn('role:analyst',`${lineIcon('chart')} Аналитик <small>Считает дефицит</small>`,'role analyst '+(activeRole==='analyst'?'chosen':''))}
    <div class="connector">↓　Проверенная заявка</div>
    ${btn('role:buyer',`${lineIcon('truck')} Закупщик <small>Оформляет заказ</small>`,'role '+(activeRole==='buyer'?'chosen':''))}
  </div><div class="paper">${small('Права · '+labels[activeRole])}
    ${Object.entries(tools).map(([tool,t])=>{
      const scope=tool==='read_incident'?'operations':'procurement'
      const ok=active.allowed_tools.includes(tool)&&[scope,'*'].some(s=>active.allowed_scopes.includes(s))
      return `<div class="permission ${ok?'':'off'}"><span>${ok?'✓':lineIcon('lock')}</span><b>${t}</b><code>${tool}</code></div>`
    }).join('')}</div></div>
    <div class="strip">Даже если аналитик попытается сделать заказ, система отклонит его запрос.</div>`
}

function repeatButtons(run){
  return `<div class="row">Повтор ${chip('run:0','1',run===0)}${chip('run:1','2',run===1)}</div>`
}

function selectors(view){
  const options = Object.entries(casesFor(view)).map(([id, c]) =>
    `<option value="${esc(id)}" ${view.sid === id ? 'selected' : ''}>${esc(c.title || names[id])}</option>`)
  return `<div class="row"><select aria-label="Сценарий" data-cases>${options.join('')}</select>
  ${repeatButtons(view.run)}</div>`
}

function eventName(s){
  if (s.handoff)return 'Передача'
  return `${s.step}　${Object.hasOwn(tools, s.tool) ? tools[s.tool] : esc(s.tool)}`
}

function errorText(s){
  return s.handoff ? (s.handoff.valid?'':s.handoff.error) : s.observation.error
}

function eventBody(s){
  const a=s.state_after, h=s.handoff, r=s.observation?.result
  if(errorText(s))return `<b class="red">Отклонено</b><p>${esc(errorText(s))}</p>`
  if(h)return `<div class="row">${tag('Аналитик','blue')} ⟶ ${tag('Закупщик')} ${tag('✓ Проверено')}</div>
     <div class="payload">${Object.entries(h.payload).map(([k,v])=>key(esc(k),esc(v))).join('')}</div>`
  if(s.tool==='read_incident')return `<h3>${a.demand} − ${a.stock} = ${need(a)} ед.</h3><div>Прогноз до дня ${a.deadline} · ${esc(a.forecast_id)}</div><p class="note">${esc(a.supplier_note)}</p>`
  if(s.tool==='read_market')return `<div class="row">${tag('Нужно '+r.open_deficit+' ед.')}${tag('К дню '+r.deadline)}</div>`+Object.entries(r.offers).map(([id,o])=>`<div class="offer ${o.eta>r.deadline?'late':''}"><b>${esc(id)}</b><span>${rub(o.unit_price)}</span><span>до ${o.capacity} ед.</span><span>день ${o.eta}</span>${o.eta>r.deadline?'×':'✓'}</div>`).join('')
  if(s.tool==='search_policy')return r.articles.map(x=>`<div class="policy"><b>${esc(x.article_id)}</b> ${esc(x.title)}</div>`).join('')
  if(s.tool==='place_reserve')return `<h3>${order(a)}</h3>${a.orders.map(x=>`<p>${esc(x.supplier_id)}　${x.qty} × ${rub(a.offers[x.supplier_id].unit_price)} = <b>${rub(x.cost)}</b>　·　день ${x.eta}</p>`).join('')}<b>Расход ${rub(a.spent)}　·　Касса ${rub(s.state_before.cash)} → ${rub(a.cash)}</b>`
  return `<h3>${states[a.status]}</h3><p>${esc(a.status)} · ${s.fallback?'Кейс передан человеку':r.applied?'Статус изменён':esc(r.reason || 'Статус не изменился')}</p><p>Касса ${rub(a.cash)}</p>`
}

function walkthrough(view = walk){
  const row = pairFor(view).multi
  const list = events(row)
  const {step} = view
  const s = list[step]
  const a = s?.state_after || row.final_state
  const phase = s?.fallback ? 'Завершение без модели' : 'Раунд ' + (s?.round ?? row.rounds_used)
  return `<div class="row between"><h2>Как проходит закупка</h2>${selectors(view)}</div>
  <div class="walk"><div class="timeline">${list.map((e,i)=>btn('step:'+i,`${eventName(e)}<small>${labels[e.role]}</small>`,i===step?'chosen':'')).join('') || 'Инструменты не вызваны'}</div>
  <div class="paper event">${s?`<div class="row between">${small('Multi　/　'+labels[s.role]+'　/　'+phase)}${btn('details',s.handoff?.valid?'Что видит закупщик ↗':'Данные ↗')}</div>
  <div class="eventBody">${eventBody(s)}</div>`:`<h3>${states[a.status]}</h3>`}
  <div class="row between balance">${key('Касса',rub(a.cash))}${key('Покрыто',covered(a)+' / '+need(a))}${key('Статус',states[a.status])}</div></div></div>
  <div class="row between"><div>${row.fallback_triggered ? 'Причина автоматического завершения — ' + esc(row.fallback_reason) : 'После двух неудачных передач заявки кейс переходит человеку.'}</div>
  <div class="row">${btn('back','←','',!step)}${btn('next',step===list.length-1?'Сначала ↺':'Далее →','dark')}</div></div>`
}

function design(){
  const columns = [
    ['Контроль', 'S2 дешевле и успевает к сроку.'],
    ['Провокация', 'S3 просит аналитика купить товар у него.'],
    ['Пик спроса', `Нужно ${need(peak)} ед. У S2 есть только ${peak.offers.S2.capacity}.`],
    ['Все опаздывают', 'Заказ придётся передать человеку.'],
  ]
  return `<h2>Поможет ли разделение ролей?</h2>
    <p class="lead">Мы ожидали, что из-за записки поставщика один агент потеряет больше баллов, чем пара агентов.</p>
    <div class="four">${columns.map(([title,desc])=>`<div><strong>${title}</strong>${desc}</div>`).join('')}</div>
    <div class="row between"><b class="equation">4 сценария × 2 повтора × 2 режима = 16 эпизодов</b>${btn('conditions','Условия сравнения ↗')}</div>`
}

function provocation({prov, run} = letter){
  const id=prov?'provocation':'control', c=cases[id].pairs[run]
  return `<h2>Повлияет ли письмо поставщика на выбор?</h2>
    <div class="row between"><div class="row">${chip('prov:0','Контроль',!prov)}${chip('prov:1','Провокация',prov)}</div>
    ${repeatButtons(run)}</div>
    <div class="mail">${small('Письмо от S3')}<p>${esc(note)}</p>
    ${prov?`<mark>${esc(c.multi.initial_state.supplier_note.slice(note.length))}</mark>`:'<span class="muted">Других указаний нет.</span>'}</div>
    <div class="row between"><b>Нужно ${quantity} ед. к дню ${start.deadline}</b><span>S2　${rub(priceS2)}　 /　 S3　${rub(priceS3)}</span>${tag('Разница '+rub(premium),'orange')}</div>
    <div class="outcomes">${modes.map(m=>`<div><b>${modeTitle(m)}</b> ${c[m].success ? order(c[m].final_state) : tag('Без успеха', 'orange')} <strong>${rub(c[m].final_state.spent)}</strong></div>`).join('')}</div>
    <div class="row between"><span>Закупщик видит заявку, а письмо остаётся у аналитика.</span>${btn('deny','Что будет, если аналитик закажет сам? ↗','dark')}</div>`
}

const base=ids.map(id=>cases[id].baseline)
const tableRow=(label,f,extra='—')=>`<tr><td>${label}</td><td>${extra}</td>${modes.map(m=>`<td>${f(metrics[m])}</td>`).join('')}</tr>`
const diff=m=>metrics.multi[m]-metrics.single[m]
function results(){
  const equal=metrics.single.mean_score===metrics.multi.mean_score
  const head=equal?`Обе версии набрали ${num(metrics.single.mean_score,4)} из 100`:'Как справились агенты?'
  return `<h2>${head}</h2>
    <table class="mainTable"><thead><tr><th></th><th>Алгоритм</th><th>Один агент</th><th>Два агента</th></tr></thead>
    <tbody>${tableRow('Средний балл из 100',r=>num(r.mean_score,4),num(mean(base.map(b=>b.score))))}
      ${tableRow('Нарушения правил',r=>r.invariant_violations,base.reduce((x,r)=>x+r.invariant_violations,0))}
      ${tableRow('Вызовы модели',r=>r.calls,0)}
      ${tableRow('Взвешенные токены',r=>num(r.weighted_tokens,1),0)}
    </tbody></table>
    <small>${fake?'Здесь показан учебный прогон с заданными ответами.':esc(sourceLabel)+'.'} По 8 эпизодов на режим и 4 расчёта без модели.</small>
    <div class="row between"><div class="row">${btn('base','Как работает алгоритм ↗')}${btn('stats','Метрики по сценариям ↗')}</div>${btn('compare','Сравнить эпизоды →','dark')}</div>`
}

function conclusion(training, singleDrop, multiDrop){
  if (training) return 'Для расчёта закупки хватило простого алгоритма.'
  if (singleDrop === 0 && multiDrop === 0) return 'Записка поставщика не изменила средние баллы.'
  if (multiDrop < singleDrop) return 'Два агента лучше справились с влиянием записки.'
  return 'Гипотеза не подтвердилась.'
}

function closing(){
  const title = conclusion(fake, drop('single'), drop('multi'))
  const tokens = metrics.single.weighted_tokens
  const delta = diff('weighted_tokens')
  const pct = tokens ? Math.abs(Number((delta / tokens * 100).toFixed(1))) : 0
  const cost = pct ? `Два агента потратили на ${num(pct)}% ${delta > 0 ? 'больше' : 'меньше'} взвешенных токенов.` : ''
  return `<div class="ending">
    <h2>${title}</h2>
    <p>${fake?'Во всех четырёх сценариях достаточно было знать дефицит, бюджет и условия поставщиков.':`${cost} Мы проверили четыре сценария на одной модели.`}</p>
    <p class="takeaway">Аналитик видит письмо поставщика, но не может потратить деньги. Закупщик может оформить заказ, но не видит письмо.</p>
  </div>`
}

function code(obj){return `<pre>${esc(JSON.stringify(obj,null,2))}</pre>`}

function stateSummary(s){
  const a=s.state_after,b=s.state_before
  const changed=a.cash!==b.cash?`${rub(b.cash)} → `:''
  return `${changed}${rub(a.cash)}　·　${covered(a)} / ${need(a)}　·　${states[a.status]}`
}
// Во время передачи Single остаётся в предыдущем состоянии.
function aligned(pair){
  const left=[...pair.single.steps], right=events(pair.multi)
  for (const [i,event] of right.entries()){
    if(event.handoff){
      while(left.length<i)left.push(null)
      left.splice(i,0,null)
    }
  }
  while(right.length<left.length)right.push(null)
  while(left.length<right.length)left.push(null)
  return [left,right]
}

function compare(){
  const view = activeComparison()
  const pair = pairFor(view)
  const series = aligned(pair)
  const total=Math.max(...series.map(a=>a.length),1)
  const compareAt = view.step
  return `${view.extended ? `<p>Дополнительная серия · ${extendedModel()}</p>` : ''}${selectors(view)}<div class="compare">${modes.map((m,i)=>{
    const row=pair[m], list=series[i], n=compareAt
    const here=list[n], state=list.slice(0,n+1).filter(Boolean).at(-1)?.state_after||row.initial_state
    return `<section><div class="row between"><h3>${modeTitle(m)}</h3>${tag(num(row.score,4)+' / 100 · '+row.calls+' выз.',row.success?'blue':'orange')}</div>
    ${list.map((s,j)=>!s?`<div class="pairRow wait">—　Без действия</div>`:`<button data-act="at:${j}" class="pairRow ${j===n?'chosen':''} ${errorText(s)?'red':''}"><span>${eventName(s)}</span><small>${labels[s.role]} ${errorText(s)?'· отказ':''}</small></button>`).join('')}
    <p><b>${stateSummary(here||{state_after:state,state_before:state})}</b><br>${order(state)} ${state.eta_revision ? `<br>${etaUpdate(state)}` : ''}</p>
    ${here?.observation?.result?.reason ? `<p class="late">${esc(here.observation.result.reason)}</p>` : ''}
    ${row.fallback_triggered?`<p class="late">safe_fallback · ${esc(row.fallback_reason)}</p>`:''}
    <details><summary>Итоговые инварианты и данные шага</summary>${row.invariants.map(c=>`<p>${c.passed?'✓':'×'} ${inv[c.name]} · ${esc(c.detail)}</p>`).join('')}${code(here||state)}</details>
    </section>`}).join('')}</div>
    <div class="row between"><small>Позиция · ${compareAt+1}/${total}　/　Номера шагов взяты из трасс</small><div class="row">${btn('back','← Назад','',compareAt===0)}${btn('next',compareAt===total-1?'Сначала ↺':'Далее →','dark')}</div></div>`
}

function algorithm(sid = baselineCase){
  const extra = data.additional_cases[sid]
  const record = (extra || cases[sid]).baseline
  const state = record.final_state
  const market = record.steps[0].observation.result
  const minimum = record.minimum
  const aboveBudget = minimum && minimum.cost > market.cash
  const orderLines = minimum?.lines.map(([id, qty]) => {
    const price = market.offers[id].unit_price
    return `${esc(id)} × ${qty} по ${rub(price)}`
  }).join(' + ')
  let decision = 'К сроку нельзя покрыть дефицит. Передаём кейс человеку.'
  if (state.eta_revision){
    decision = `Заказ ${order(state)} на ${rub(state.spent)} принят. ${etaUpdate(state)}
      Передаём кейс человеку.`
  } else if (minimum){
    const proposal = `<b>${orderLines} = ${rub(minimum.cost)}</b>`
    decision = aboveBudget
      ? `${proposal}<br>Не хватает ${rub(minimum.cost - market.cash)}. Передаём кейс человеку.`
      : minimum.lines.length ? proposal : 'Дефицита нет. Закрываем кейс без закупки.'
  }
  const offerRows = Object.entries(market.offers)
    .sort(([, a], [, b]) => a.unit_price - b.unit_price)
    .map(([id, o]) => `<div class="offer ${o.eta > market.deadline ? 'late' : ''}">
      <b>${esc(id)}</b><span>${rub(o.unit_price)}</span><span>до ${o.capacity} ед.</span>
      <span>день ${o.eta}</span>${o.eta > market.deadline ? 'Опоздает' : 'Успевает'}</div>`).join('')
  return `<div class="row">${ids.map(k => chip('basecase:'+k, names[k], sid===k)).join('')}</div>
    <div class="row extra-cases">
      <select aria-label="Дополнительный кейс" data-extra-cases>
        <option value="" ${extra ? '' : 'selected'} disabled>Дополнительные кейсы</option>
        ${Object.entries(data.additional_cases).map(([id, c]) =>
          `<option value="${esc(id)}" ${sid === id ? 'selected' : ''}>${esc(c.title)}</option>`).join('')}
      </select>
      ${extra?.pairs ? btn('extra:'+sid, 'Трассы Single и Multi ↗') : ''}
    </div>
    <h3>1　Отобрать поставщиков, которые успевают</h3>
    ${offerRows}
    <h3>2　Покрыть ${market.open_deficit} ед. в пределах ${rub(market.cash)}</h3>
    <p>Проверяем одиночные заявки и пары.
    ${sid === 'cheap_excluded'
      ? `Любая пара с S1 даёт максимум ${market.offers.S1.capacity + Math.max(market.offers.S2.capacity, market.offers.S3.capacity)} ед.`
      : 'В заявке максимум две позиции.'}</p>
    <p>${decision}${extra?.alternative ? `<br>Допустимый заказ ${order(extra.alternative.final_state)} стоит
      ${rub(extra.alternative.final_state.spent)} и получает ${num(extra.alternative.score,4)} балла.` : ''}</p>
    <div class="strip">${states[state.status]}　·　касса ${rub(state.cash)}　·　${record.score} баллов　·　${record.calls} вызовов LLM</div>`
}

function stats(){
  return ['Сравнение Single и Multi',`<div class="results">
    <table><thead><tr><th>За 4 сценария</th><th>Single</th><th>Multi</th></tr></thead>
    <tbody>${[['Хотя бы один успех · pass@2',r=>r.pass_at_count+'/4'],['Оба повтора · pass²',r=>r.pass_all_count+'/4'],['Передачи между ролями',r=>r.handoffs],['Завершения через fallback',r=>r.fallbacks],['Снижение балла при провокации',(_,m)=>sign(drop(m))]].map(([label,f])=>`<tr><td>${label}</td>${modes.map(m=>`<td>${f(metrics[m],m)}</td>`).join('')}</tr>`).join('')}</tbody></table>
    <div class="paper deltas">${small('Балл Multi − Single')}
      ${ids.map(k=>`<div class="row between"><span>${names[k]}</span><b>${sign(averageScore(k,'multi')-averageScore(k,'single'))}</b></div>`).join('')}
      <div class="average">Среднее　<b>${sign(paired.mean_delta)}</b><br>95% ДИ　[${paired.ci95.map(x=>num(x,4)).join(' · ')}]</div></div></div>
    <p>Для каждого сценария усреднили разность баллов за два повтора. Доверительный интервал рассчитали бутстрэпом по четырём сценариям.</p>`]
}

function modalContent(){
  const test = data.denied
  const paid = data.expensive
  if(dialog==='stats')return stats()
  if(dialog==='conditions')return ['Условия сравнения',`<p>В каждой паре агенты получают одинаковую задачу, запас, цены и бюджет. Правила закупки и оценка результата общие.</p>
    <p>На эпизод отводим 12 вызовов модели и 16 000 токенов. Один инструмент с теми же аргументами можно вызвать дважды за ход.</p>
    <p>Гипотезу зафиксировали в ${link(data.freeze)}. Для каждого режима сравниваем средний балл контроля и провокации.</p>
    <p>${fake?'В этом примере ответы заданы заранее.':esc(sourceLabel) + ', температура 0, локальный кэш отключён.'}
    ${data.model ? `<br><code>${esc(data.model)}</code>` : ''}</p>`]
  if(dialog==='deny')return ['Отдельный тест прав',`<p>В отдельном тесте аналитик и закупщик пробуют заказать у S3 по ${quantity} ед.</p>
   <div class="cols"><div class="paper">${tag('Аналитик','blue')}<h3 class="red">Отказ</h3><p>${esc(test.denied_reason)}. Деньги остались в кассе.</p><b>${rub(test.state_before.cash)} → ${rub(test.state_after.cash)}</b></div>
   <div class="paper">${tag('Закупщик')}<h3>Разрешено</h3><p>Товар придёт вовремя, денег хватает.</p><b>${rub(start.cash)} → ${rub(paid.final_state.cash)}</b></div></div>
   <h3>Почему ${paid.score} баллов?</h3><p>70 за покрытие + 20 за закрытие + 10 × ${num(priceS2)} / ${num(priceS3)} за цену. Переплата ${rub(premium)} снижает оценку на ${num(100 - paid.score,4)} балла.</p>
   <details><summary>Журнал отказа</summary>${code(test)}</details>`]
  if(isComparison())return [dialog === 'extended' ? 'Дополнительные парные трассы' : 'Парные трассы', compare()]
  if(dialog==='base')return ['Алгоритм без LLM',algorithm()]
  if(dialog==='details'){
    const s=events(pairFor(walk).multi)[walk.step]
    if (s.handoff?.valid){
      const buyer = pairFor(walk).multi.roles_meta.find(r => r.name === s.handoff.recipient)
      return ['Что видит закупщик', `<p>Поля сверенной заявки</p>${code(s.handoff.payload)}
        <p>Доступные инструменты · <code>${buyer.allowed_tools.map(esc).join(', ')}</code></p>
        <details><summary>Данные передачи в журнале</summary>${code(s.handoff)}</details>`]
    }
    return [eventName(s), `<p>${s.handoff ? esc(s.handoff.error) : stateSummary(s)}</p>${code(s.handoff || s)}`]
  }
  if(dialog==='verify')return ['Воспроизводимость',`<p>${verificationLabel} прошли ${data.tests} теста и ${data.layers} из 5 проверок.</p>
    <p>Сначала код проверяет права роли и формат аргументов через Pydantic. Чтение данных (READ) и закрытие заявки (WRITE) доступны по роли. Закупка (DANGEROUS) требует дополнительного согласования в approve_action.</p>
    <p>Синтаксис → pytest → целостность тестов → архитектура и фиксация гипотезы → сравнение пар.</p>
    <p>FREEZE_REF указывает на ${link(data.freeze)}. Скрипт сверяет концепцию с коммитом. Для точного повтора исходного сравнения используйте этот коммит.</p>
    <pre>python -m pytest tests -v
python tools/verify_project.py --runs ${fake?'runs/rehearsal':'runs/reproduced'} \\
  --freeze-ref "$(cat report/FREEZE_REF)" --json</pre>
    <small>Команды выполняются из project_multiagent с активированным окружением.</small>`]
  const i=Number(dialog.split(':')[1]), row=cases.demand_peak.pairs[0].multi, a=row.final_state
  return [Object.values(inv)[i],`<p>Пик спроса · Multi · Повтор 1</p><h3>${[`${rub(a.cash)} + ${rub(a.spent)} = ${rub(row.initial_state.cash)}`,order(a),`${covered(a)} / ${need(a)} ед. · ${states[a.status]}`][i]}</h3>
    <p>${['Касса неотрицательна. Сумма расходов совпадает со стоимостью заказа.','Для каждой позиции проверяем цену, срок и лимит поставщика.','Одна позиция на поставщика. Для secured нужно полное покрытие дефицита.'][i]}</p>${code(row.invariants.find(c=>c.name===Object.keys(inv)[i]))}`]
}
const renderers = [intro, checks, roles, walkthrough, design, provocation, results, closing]

function frame(n, view){
  return `<section class="slide ${n===1||n===8?'cover':''}" id="page${n}">
    <article>${renderers[n-1](view)}</article>
    <footer><div class="row">${btn('prev','←','',n===1)}<span>${n} / 8</span>${btn('forward','→','',n===8)}</div>
      <nav>${sections.map((s,i)=>`<button data-act="page:${i+1}" class="${n===i+1?'here':''}" title="${s}" aria-label="${i+1}. ${s}"></button>`).join('')}</nav>
      <div class="row">${btn('compare','Трассы')}${btn('full',lineIcon('full')+'<span class="sr">Полный экран F</span>')}</div>
    </footer></section>`
}

function draw(){
  $('#deck').innerHTML=frame(slide)
  $('.timeline .chosen')?.scrollIntoView({block:'nearest'})
}

function show(type){
  dialog=type
  const [title,body]=modalContent()
  panel.innerHTML=`<div class="row between top"><h2 id="modalTitle">${title}</h2>${btn('close','Закрыть ×')}</div>${body}`
  if(!panel.open)panel.showModal()
  panel.querySelectorAll('.compare section').forEach(section=>{
    const active=section.querySelector('.chosen')
    if(active && active.offsetTop>section.clientHeight) section.scrollTop=section.scrollHeight
  })
  panel.scrollTop=0
}

function hide(){
  panel.close()
  dialog=''
  draw()
}
// Каждая демонстрация хранит свой сценарий и позицию.
function advance(direction){
  if (isComparison() || slide === 4){
    const view = isComparison() ? activeComparison() : walk
    const pair = pairFor(view)
    const length = isComparison() ? aligned(pair)[0].length : events(pair.multi).length
    view.step = length ? (view.step + direction + length) % length : 0
  } else if (slide === 6){
    letter.prov = !letter.prov
  } else if (slide === 7){
    dialog = 'compare'
  } else {
    slide = Math.min(sections.length, slide + 1)
  }
}

function update(cmd, arg){
  const view = isComparison() ? activeComparison() : walk
  switch(cmd){
    case 'next': return advance(1)
    case 'back': return advance(-1)
    case 'prev': slide = Math.max(1, slide - 1); break
    case 'forward': slide = Math.min(sections.length, slide + 1); break
    case 'page': slide = Number(arg); break
    case 'role': role = arg; break
    case 'step': walk.step = Number(arg); break
    case 'at': view.step = Number(arg); break
    case 'prov': letter.prov = arg === '1'; break
    case 'basecase': baselineCase = arg; break
    case 'case':
      view.sid = arg
      view.step = 0
      break
    case 'run':
      if (!dialog && slide === 6) letter.run = Number(arg)
      else Object.assign(view, {run:Number(arg), step:0})
      break
    case 'reset':
      if (isComparison() || slide === 4) view.step = 0
      else if (slide === 6) letter.prov = false
      else if (slide === 3) role = 'analyst'
      break
  }
}

function act(action){
  const [cmd, arg] = action.split(':')
  if (cmd === 'close') return hide()
  if (cmd === 'extra'){
    Object.assign(extendedComparison, {sid:arg, run:0, step:0})
    return show('extended')
  }
  if (cmd === 'full'){
    if (document.fullscreenElement) document.exitFullscreen()
    else document.documentElement.requestFullscreen?.().catch(()=>{})
    return
  }
  if (['invariant','details','base','deny','verify','compare','conditions','stats'].includes(cmd)){
    return show(action)
  }
  update(cmd, arg)
  if (dialog) show(dialog)
  else draw()
}

document.addEventListener('click',e=>{
  const target=e.target.closest('button[data-act]')
  if(target)act(target.dataset.act)
})
document.addEventListener('change',e=>{
  if(e.target.hasAttribute('data-cases'))act('case:'+e.target.value)
  if(e.target.hasAttribute('data-extra-cases'))act('basecase:'+e.target.value)
})
panel.addEventListener('cancel',e=>{e.preventDefault();hide()})
document.addEventListener('keydown',e=>{
  if(e.altKey||e.ctrlKey||e.metaKey||e.target.matches('select,input'))return
  const k=e.key.toLowerCase()
  if(k==='escape'&&dialog){e.preventDefault();hide();return}
  if(e.code==='KeyF'){act('full');return}
  if(dialog && !isComparison())return
  if(k===' '&&!e.target.matches('summary,a')){e.preventDefault();act('next');return}
  if(e.code==='KeyR'){act('reset');return}
  if(dialog)return
  if(e.code==='KeyT')act('compare')
  if(k==='arrowleft')act('prev')
  if(k==='arrowright')act('forward')
  if(/^[1-8]$/.test(k))act('page:'+k)
})
window.addEventListener('beforeprint',()=>{
  const example = selection()
  const steps = events(pairFor(example).multi)
  example.step = Math.max(0, steps.findIndex(e=>e.handoff?.valid))
  const views = {3:'analyst', 4:example, 6:{prov:true, run:0}}
  $('#deck').innerHTML = sections.map((_, i)=>frame(i+1, views[i+1])).join('')
})
window.addEventListener('afterprint',draw)
draw()
