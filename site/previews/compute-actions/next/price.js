// Published prices and example inputs are separate. Source links live in compare.mjs.
export const reference = {
  devices:7, days:30, idle:4.4, watts:25.3,
  homeRate:.404, officeRate:.3631, homeUS:.1723, officeUS:.1337,
  personal:4, perDevice:3, rent:44, buy:520,
  hostedRate:.006, allowance:{free:12,team:18,used:0,public:0}
};
export const serverMinutes=reference.days*24*60;
export const fleetMinutes=serverMinutes*reference.devices;
export const defaults={
  pool:'personal', availability:30, runs:600, duration:20, plan:'free',
  rent:reference.rent, actual:null, buy:reference.buy, upkeep:0, years:2,
  watts:reference.watts, idle:reference.idle, off:false, kwh:null
};
defaults.minutes=defaults.runs*defaults.duration;
export function availableMinutes(percent){
  if(!Number.isFinite(percent)||percent<0||percent>100)throw new RangeError('Availability must be between 0 and 100 percent');
  return Math.floor(fleetMinutes*percent/100);
}
// The job-count slide uses whole-minute jobs. Choose an exact factorization
// of the available time, keeping the current duration whenever possible.
export function fullSchedule(capacity,duration){
  if(capacity===0)return {runs:0,duration};
  const fits=d=>capacity%d===0&&capacity/d<=5400;
  if(fits(duration))return {runs:capacity/duration,duration};
  for(let d=60;d>=1;d--)if(fits(d))return {runs:capacity/d,duration:d};
  throw new RangeError('Use whole availability percentages');
}
const money=n=>Math.round((n+1e-9)*100)/100;
export function runnerEstimate(input={},id=11,ru=true){
  const s={...defaults,...input};
  const t=(a,b)=>ru?a:b, lang=ru?'ru-RU':'en-US';
  const fmt=new Intl.NumberFormat(lang,{maximumFractionDigits:4});
  const decimal=new Intl.NumberFormat(lang,{minimumFractionDigits:2,maximumFractionDigits:2});
  const num=n=>fmt.format(n);
  const cash=n=>{
    const a=money(Math.abs(n));
    return '$'+(Number.isInteger(a)?num(a):decimal.format(a));
  };
  const diff=n=>n>0?t('Дешевле на ','Save ')+cash(n):n<0?t('Дороже на ','Extra ')+cash(n):t('Поровну','Equal');
  const org=s.pool==='org',pool=org?reference.devices*reference.perDevice:reference.personal;
  const preset=org?reference.officeRate:reference.homeRate;
  const tariff=s.kwh??preset;
  const capacity=availableMinutes(s.availability);
  const minutes=id===30?s.runs*s.duration:s.minutes;
  if(!Number.isInteger(minutes)||minutes<0||minutes>fleetMinutes)throw new RangeError('Invalid job minutes');
  // Availability constrains capacity, not demand. Avoid quoting savings for
  // a workload the user's devices can't finish without extra cloud capacity.
  const shortfall=Math.max(0,minutes-capacity), fits=shortfall===0;
  const quoted=value=>fits?value:'—';
  const hours=minutes/60,idle=s.off?0:s.idle,delta=Math.max(0,s.watts-idle);
  const perMinute=delta*tariff/60000,units=hours*delta/1000;
  const power=money(units*tariff),compute=money(pool+power);
  const fullPower=money(capacity*perMinute);
  const publicRepo=s.plan==='public',credit=reference.allowance[s.plan];
  const charge=m=>publicRepo?0:Math.max(0,m*reference.hostedRate-credit);
  const billed=id===21&&s.actual!==null;
  const hosted=money(billed?s.actual:charge(minutes));
  // The rental example keeps at least one Linux VM for the month.
  const servers=m=>Math.max(1,Math.ceil(m/serverMinutes));
  const count=servers(minutes),months=s.years*12;
  const hardware=money(count*s.buy),care=money(count*s.upkeep*months);
  const ownedIdleHours=(count*serverMinutes-minutes)/60;
  const ownedKwh=(hours*s.watts+ownedIdleHours*s.idle)/1000;
  const ownedPower=money(ownedKwh*tariff);
  const ownership=money(hardware+care+months*ownedPower);
  const self=id===28?money(ownership/months):money(count*s.rent);
  const gh=money(hosted-compute),sh=money(self-compute);
  const remainder=reference.hostedRate-perMinute;
  const cross=publicRepo||remainder<=0?Infinity:(credit+pool)/remainder;
  const plan=publicRepo?t('Публичный репозиторий','Public repo'):s.plan==='used'?t('Лимит исчерпан','No credit left'):s.plan==='team'?'GitHub Pro / Team':'GitHub Free';
  const usedCredit=Math.min(credit,money(minutes*reference.hostedRate));
  const hostBasis=billed?t('Ваш счёт за месяц','Your monthly bill'):publicRepo?t('Стандартный раннер','Standard public runner'):
    num(minutes)+' × $'+num(reference.hostedRate)+(usedCredit?' − '+cash(usedCredit):'');
  const perMonth=t('/мес.','/mo');
  const priceSet=s.rent!==reference.rent;
  const vals={
    minutes:num(minutes),hours:num(hours),runs:num(s.runs),duration:num(s.duration),
    availability:num(s.availability)+'%',capacity:num(capacity),deviceHours:num(capacity/reference.devices/60),
    shortfall:num(shortfall),minShare:Math.ceil(minutes/fleetMinutes*100)+'%',
    hostMonth:cash(hosted)+perMonth,rentMonth:cash(self)+perMonth,computeMonth:quoted(cash(compute)+perMonth),
    rentCompact:priceSet?t('Ваша аренда','Your rent'):t('Аренда AWS','AWS rental'),
    selfTitle:priceSet?t('Своя аренда','Your rental'):'Self-hosted · AWS',
    minuteRule:publicRepo?'$0':t('По тарифу','Per plan'),rentLabel:priceSet?'Linux':'AWS',rented:s.rent?t('Да','Yes'):t('Нет','No'),
    plan,hosted:cash(hosted),self:cash(self),compute:quoted(cash(compute)),pool:cash(pool),power:cash(power),
    count:num(count),rentBasis:count+' × '+cash(s.rent),rentRate:cash(s.rent)+perMonth,
    rental:priceSet?t('Ваша аренда','Your rental'):'AWS Lightsail',
    rentalTotal:(priceSet?t('Аренда','Rent'):'Lightsail')+' · '+count+' × '+cash(s.rent)+perMonth,
    ghRate:billed?cash(hosted)+perMonth:publicRepo?'$0'+t('/мин','/min'):'$'+num(reference.hostedRate)+t('/мин','/min'),
    ghSource:billed?t('Ваш счёт','Your bill'):'GitHub Linux',
    ghGross:cash(publicRepo?0:minutes*reference.hostedRate),usedCredit:cash(usedCredit),credit:cash(credit),
    normalRate:'$'+num(reference.hostedRate),
    energyRule:s.off?t('Без CI устройства были бы выключены. Учитываем всю энергию за время работы.','Devices would be off, so jobs incur the full power draw.'):
      t('Устройства уже включены. Учитываем только то, что задания потребляют сверх простоя.','Devices are already on. Only the extra power above idle is charged to CI.'),
    delta:num(delta),watts:num(s.watts),idle:num(idle),idleOn:num(s.idle),units:num(units),
    kwh:'$'+num(tariff),preset:'$'+num(preset),national:'$'+num(org?reference.officeUS:reference.homeUS),
    sector:org?t('для бизнеса','business'):t('для дома','residential'),
    fullPower:cash(fullPower),powerRate:quoted(cash(power)+perMonth),
    vsHost:quoted(diff(gh)),vsRent:quoted(diff(sh)),
    bigRent:quoted(cash(12*sh)),bigLabel:!fits?t('Расчёт','Estimate'):sh>0?t('Экономия','Savings'):sh<0?t('Доплата','Extra cost'):t('Разница','Difference'),
    annualCost:quoted(cash(12*compute)),annualLease:cash(12*self),
    buy:cash(hardware),unitBuy:cash(s.buy),care:cash(care),ownedPower:cash(ownedPower*months),
    hardwareSource:s.buy===reference.buy?'GEEKOM A5':t('Ваша цена','Your price'),
    ownedIdleHours:num(ownedIdleHours),ownedKwh:num(ownedKwh),unitUpkeep:cash(s.upkeep),
    ownedMonthly:cash(ownedPower),ownership:cash(ownership),runCost:quoted(cash(compute*months)),months:num(months),vsBuy:quoted(diff(money(ownership-compute*months))),
    upkeep:cash(months*ownedPower+care),buyFormula:cash(ownership)+' / '+months,
    hostedFormula:hostBasis,computeFormula:quoted(cash(pool)+' + '+cash(power)),
    poolOffer:org?t('Семь устройств стоят $21 в месяц плюс электричество.','Seven devices cost $21 a month, plus electricity.'):t('Семь устройств стоят $4 в месяц плюс электричество.','Seven devices cost $4 a month, plus electricity.'),
    poolText:org?t('7 устройств × $3','7 devices × $3'):t('7 устройств','7 devices'),
    tariff:publicRepo?t('Стандартные раннеры бесплатны','Standard runners are free'):t('Включено ','Allowance ')+cash(credit),
    breakEven:publicRepo?t('На стандартном раннере GitHub минуты бесплатны.','Standard GitHub runners are free for public repos.'):
      cross>=capacity?t('При этой доступности экономии относительно GitHub нет.','No savings over GitHub at this capacity.'):
      t('Пул дешевле примерно с ','Pool costs less from about ')+num(Math.floor(cross)+1)+t(' мин/мес.',' min/month.'),
    over:publicRepo?'0':num(Math.max(0,minutes-credit/reference.hostedRate))
  };
  return {hosted,self,compute,minutes,credit,publicRepo,billed,pool,tariff,power,units,perMinute,count,
    ownership,ownedPower,gh,sh,vals,charge,servers,capacity,shortfall,fits};
}
