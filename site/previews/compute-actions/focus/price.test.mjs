import {test} from 'node:test';
import assert from 'node:assert/strict';
import {initial,estimate,runnerMinutes,maxMinutes} from './price.mjs';

const run=(overrides={})=>estimate({...initial,...overrides});

test('two runner-months, with the same total workload on every platform',()=>{
  const m=run();
  assert.equal(initial.minutes,86400);
  assert.equal(m.count,2);
  assert.equal(m.perDevice,12960);
  assert.equal(m.devices,7);
  assert.equal(m.available,90720);
  assert.equal(m.hours,1440);
  assert.equal(m.hardware,1040);
  assert.equal(m.electricity,16.30);
  assert.equal(m.pcPower,19.74);
  assert.deepEqual(m.cost,{git:506.40,rent:88,buy:63.07,compute:20.30});
  assert.equal(m.total.buy,1513.76);
  assert.equal(m.saving('git'),486.10);
});
test('round up each count separately using actual minutes',()=>{
  for(const [minutes,count,devices] of [
    [1,1,1],[12000,1,1],[12960,1,1],[12961,1,2],[25920,1,2],
    [43200,1,4],[43201,2,4],[51840,2,4],[51841,2,5],[86401,3,7],
    [90720,3,7],[90721,3,8],[maxMinutes,12,40]
  ]){
    const m=run({minutes});
    assert.equal(m.count,count);
    assert.equal(m.devices,devices);
    assert.equal(m.cost.rent,44*count);
    assert.equal(m.hardware,520*count);
  }
  assert.deepEqual(run({minutes:12000}).cost,{git:60,rent:44,buy:25.65,compute:2.26});
});
test('the idle fraction changes the pool only',()=>{
  for(const [availability,devices] of [[1,200],[20,10],[25,8],[30,7],[40,5],[50,4],[99,3],[100,2]]){
    const m=run({availability});
    assert.equal(m.devices,devices);
    assert.equal(m.count,2);
    assert.equal(m.cost.rent,88);
    assert.equal(m.electricity,16.30);
    assert.equal(m.cost.git,506.40);
    assert.equal(m.cost.buy,63.07);
  }
});
test('positive demand with no idle time cannot be priced. Zero demand needs no machines',()=>{
  const m=run({availability:0});
  assert.equal(m.devices,null);
  assert.equal(m.cost.compute,null);
  assert.equal(m.total.compute,null);
  assert.equal(m.saving('git'),null);
  assert.equal(m.cost.rent,88);
  for(const availability of [0,30,100]){
    const z=run({minutes:0,availability});
    assert.equal(z.devices,0);
    assert.equal(z.count,0);
    assert.deepEqual(z.cost,{git:0,rent:0,buy:0,compute:0});
  }
});
test('bill only the required subscription using bundles and extra slots',()=>{
  for(const [i,price] of [0,0,0,1,2,3,4,4,5,6,7,7.50,7.50,8.50].entries()){
    const minutes=i*12960;
    assert.equal(run({minutes}).monthly,price);
    assert.equal(run({minutes,pool:'org'}).monthly,i*3);
  }
  assert.equal(run({pool:'org'}).cost.compute,37.30);
});
test('Bonaire electricity is independent of the subscription, including overrides',()=>{
  for(const kwh of [null,0,0.26]){
    const personal=run({kwh}),office=run({pool:'org',kwh});
    assert.equal(personal.rate,kwh??0.5417);
    assert.equal(office.rate,personal.rate);
    assert.equal(office.electricity,personal.electricity);
    assert.equal(office.pcPower,personal.pcPower);
    assert.equal(office.cost.buy,personal.cost.buy);
    assert.equal(office.monthly-personal.monthly,17);
  }
});
test('for every percentage both counts cover the demand with no redundant machines',()=>{
  for(let availability=1;availability<=100;availability++){
    for(const minutes of [1,12960,43200,43201,86400,maxMinutes]){
      const m=run({minutes,availability});
      assert.ok(m.available>=minutes&&m.available-m.perDevice<minutes);
      assert.ok(m.count*runnerMinutes>=minutes&&(m.count-1)*runnerMinutes<minutes);
    }
  }
});
test('credit applies once. Other overrides keep their units',()=>{
  assert.equal(run({plan:'team'}).cost.git,500.40);
  assert.equal(run({plan:'used'}).cost.git,518.40);
  assert.equal(run({minutes:1000}).cost.git,0);
  assert.ok(run({minutes:1000}).saving('git')<0);
  assert.equal(run({off:true}).cost.compute,23.74);
  assert.equal(run({kwh:0}).cost.compute,4);
  assert.equal(run({kwh:0,buy:300,months:12}).cost.buy,50);
  assert.equal(run({buy:300,months:36,kwh:0}).total.buy,600);
  assert.equal(run({rent:33}).cost.rent,66);
});
