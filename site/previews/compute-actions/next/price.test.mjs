import {test} from 'node:test';
import assert from 'node:assert/strict';
import {availableMinutes,fullSchedule,serverMinutes,fleetMinutes,runnerEstimate as estimate} from './price.js';
import {render} from './designs.mjs';

test('Availability limits fleet time without changing the requested work',()=>{
  assert.equal(serverMinutes,43200);
  assert.equal(fleetMinutes,302400);
  assert.equal(estimate().capacity,90720);
  assert.equal(estimate({availability:50}).capacity,151200);
  assert.equal(estimate({availability:100}).compute,estimate().compute);
  const low=estimate({availability:3});
  assert.deepEqual([low.minutes,low.shortfall,low.vals.minShare],[12000,2928,'4%']);
  assert.equal(estimate({availability:4}).fits,true);
  for(const k of ['compute','vsHost','vsRent','vsBuy','bigRent','annualCost','runCost','powerRate'])assert.equal(low.vals[k],'—');
  assert.equal(estimate({availability:0,minutes:0}).compute,4);
  assert.equal(estimate({availability:0,minutes:0}).power,0);
  for(const p of [-1,101,NaN])assert.throws(()=>availableMinutes(p),RangeError);
  assert.throws(()=>estimate({minutes:-1}),RangeError);
  assert.throws(()=>estimate({minutes:fleetMinutes+1}),RangeError);
});
test('Full pool schedule can be expressed with whole-minute jobs for every slider position',()=>{
  for(let availability=0;availability<=100;availability++){
    const cap=availableMinutes(availability);
    const schedule=fullSchedule(cap,20);
    assert.ok(schedule.runs<=5400&&Number.isInteger(schedule.runs));
    assert.ok(schedule.duration>=1&&schedule.duration<=60);
    const m=estimate({availability,...schedule},30);
    assert.equal(m.minutes,cap);
    assert.ok(m.fits);
  }
});
test('Default personal plan, Linux power and monthly hosted rates',()=>{
  const {pool,minutes,units,compute,hosted,power,self,gh,sh}=estimate();
  assert.equal(minutes,600*20);
  assert.equal(units,4.18);
  assert.deepEqual([pool,power,compute],[4,1.69,5.69]);
  assert.deepEqual([hosted,self,gh,sh],[60,44,54.31,38.31]);
  assert.equal(estimate({minutes:90720}).compute,16.77);
  assert.equal(estimate({off:true}).compute,6.04);
  assert.equal(estimate({kwh:0}).compute,4);
  assert.equal(estimate({kwh:.25,watts:35,idle:0}).compute,5.75);
  assert.equal(estimate({availability:100,minutes:fleetMinutes}).compute,46.56);
});
test('Organization uses commercial power rate and seven monthly subscriptions',()=>{
  const {pool,power,compute,gh,sh}=estimate({pool:'org'});
  assert.deepEqual([pool,power,compute,gh,sh],[21,1.52,22.52,37.48,21.48]);
  assert.equal(estimate({pool:'org',kwh:.25}).compute,22.05);
  assert.equal(estimate({pool:'org',minutes:90720}).compute,32.47);
  assert.equal(estimate({pool:'org',plan:'team'}).gh,31.48);
});
test('Private allowances, public repositories, paid invoice and no extra rental',()=>{
  assert.equal(estimate({minutes:2000}).hosted,0);
  assert.equal(estimate({minutes:0}).vals.usedCredit,'$0');
  assert.equal(estimate({minutes:100}).vals.usedCredit,'$0,60');
  assert.equal(estimate({minutes:100}).vals.hostedFormula,'100 × $0,006 − $0,60');
  assert.equal(estimate({minutes:12000}).vals.usedCredit,'$12');
  assert.equal(estimate({minutes:3000,plan:'team'}).hosted,0);
  assert.equal(estimate({plan:'used'}).hosted,72);
  assert.equal(estimate({plan:'public',minutes:90720}).hosted,0);
  assert.equal(estimate({plan:'public'}).gh,-5.69);
  assert.equal(estimate({rent:0}).sh,-5.69);
  assert.equal(estimate({rent:13}).vals.rental,'Ваша аренда');
  assert.equal(estimate({minutes:43200}).self,44);
  assert.equal(estimate({minutes:43201}).self,88);
  assert.equal(estimate({minutes:90720}).self,132);
  assert.equal(estimate({minutes:90720}).hosted,532.32);
  assert.equal(estimate({minutes:90720}).gh,515.55);
  assert.equal(estimate({minutes:2000},21).hosted,0);
  assert.equal(estimate({actual:0},21).gh,-5.69);
  assert.equal(estimate({actual:27},21).vals.ghSource,'Ваш счёт');
});
test('Year of monthly bills and hardware purchase',()=>{
  assert.equal(estimate({},14).vals.bigRent,'$459,72');
  assert.equal(estimate({pool:'org'},14,false).vals.bigRent,'$257.76');
  assert.equal(estimate({},28).ownership,591.28);
  assert.equal(estimate({},28).vals.vsBuy,'Дешевле на $454,72');
  assert.equal(estimate({upkeep:1},28).ownership,615.28);
  assert.equal(estimate({off:true},28).ownership,591.28);
});
test('All examples use the same personal default, interactive inputs and linked sources',()=>{
  for(const lang of ['ru','en'])for(let id=11;id<=30;id++){
    const html=render(id,lang,''),{vals}=estimate({},id,lang==='ru');
    assert.match(html,/data-value="personal" aria-pressed="true"/);
    assert.match(html,/data-field="availability"/);
    assert.match(html,/docs.github.com\/en\/billing\/reference\/actions-runner-pricing/);
    assert.match(html,/cnx-software.com/);
    assert.match(html,/eia.gov/);
    if(id!==28)assert.match(html,/aws.amazon.com\/lightsail\/pricing/);
    assert.doesNotMatch(html,/Mac mini|My Remote Mac|\$85\b|30%|90.720/);
    for(const [,key] of html.matchAll(/data-cost="([^"]+)"/g))assert.ok(key in vals,key);
  }
});
