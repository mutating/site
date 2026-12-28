import {reference} from '../next/price.js';

// WEB Bonaire, metered (postpaid) consumption from 1 January 2027.
// The existing connection's fixed fee is independent of CI usage.
export const bonaireRate=0.5417;
export const machineHours=reference.days*24;
export const runnerMinutes=machineHours*60;
export const maxMinutes=runnerMinutes*12;
export const initial = {
  pool:'personal', availability:30, minutes:2*runnerMinutes, months:24, plan:'free',
  buy:reference.buy, rent:reference.rent, watts:reference.watts, idle:reference.idle,
  off:false, kwh:null
};

// The personal tariff allows extra devices over a bundle. The next bundle
// may be cheaper even if one included slot is left unused.
const bundles=[{size:2,price:0},{size:7,price:reference.personal},{size:12,price:7.50}];
function personalPlan(devices){
  return bundles.map(({size,price})=>{
    const extra=Math.max(0,devices-size);
    return {size,price,extra,monthly:price+extra};
  }).reduce((best,option)=>option.monthly<best.monthly?option:best);
}
export const cents = n=>Math.round((n+Number.EPSILON)*100)/100;

export function estimate(s){
  const org=s.pool==='org';
  // Both counts start from the actual workload, never the rounded runner
  // count. Integer minute capacities keep exact boundaries stable.
  const count=Math.ceil(s.minutes/runnerMinutes);
  const perDevice=runnerMinutes*s.availability/100;
  const devices=s.minutes===0?0:perDevice>0?Math.ceil(s.minutes/perDevice):null;
  const fits=devices!==null;
  const available=fits?devices*perDevice:0;
  const hours=s.minutes/60;
  const plan=fits&&!org?personalPlan(devices):null;
  const monthly=!fits?null:org?cents(devices*reference.perDevice):plan.monthly;
  const rate=s.kwh??bonaireRate;
  const extra=s.watts-(s.off?0:s.idle);
  const kwh=hours*extra/1000;
  const electricity=fits?cents(kwh*rate):null;
  const idleHours=count*machineHours-hours;
  const pcKwh=(idleHours*s.idle+hours*s.watts)/1000;
  const pcPower=cents(pcKwh*rate);
  const gross=cents(s.minutes*reference.hostedRate);
  const allowance=reference.allowance[s.plan];
  const credit=Math.min(allowance,gross);
  const hardware=cents(count*s.buy);
  const amortized=cents(hardware/s.months);
  const cost={
    git:cents(gross-credit),
    rent:cents(count*s.rent),
    buy:cents(amortized+pcPower),
    compute:fits?cents(monthly+electricity):null
  };
  // The purchase is paid in full on day one. Do not multiply a rounded
  // amortization figure by the number of months to calculate total cost.
  const through=(key,m)=>key==='buy'?cents(hardware+pcPower*m):cost[key]===null?null:cents(cost[key]*m);
  const total=Object.fromEntries(Object.keys(cost).map(k=>[k,through(k,s.months)]));
  const saving=(k,period=cost)=>fits?cents(period[k]-period.compute):null;
  return {org,perDevice,devices,available,fits,plan,count,hours,monthly,rate,extra,kwh,
    electricity,idleHours,pcKwh,pcPower,gross,allowance,credit,hardware,amortized,cost,total,through,saving};
}
