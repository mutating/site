const cents = value => Math.round((value + Number.EPSILON) * 100) / 100;

// A larger bundle can be cheaper even if one of its slots goes unused.
function personalPlan(devices, rates) {
  return rates.bundles.map(({ size, price }) => {
    const extra = Math.max(0, devices - size);
    return { size, price, extra, monthly: cents(price + extra * rates.extra) };
  }).reduce((best, plan) => plan.monthly < best.monthly ? plan : best);
}

export function estimateActions(state, rates) {
  const { minutes, availability, months, watts, idle, kwh: rate } = state;
  // Both counts start with actual job minutes. Rounding the runner count
  // before applying availability would overestimate the pool size.
  const runners = Math.ceil(minutes / rates.runnerMinutes);
  const perDevice = rates.runnerMinutes * availability / 100;
  const devices = !minutes ? 0 : perDevice ? Math.ceil(minutes / perDevice) : null;
  const fits = devices !== null;
  const bundle = fits && state.pool === 'personal' ? personalPlan(devices, rates) : null;
  const monthly = !fits ? null : bundle ? bundle.monthly : cents(devices * rates.organization);

  // An existing, powered-on device incurs only the additional load.
  // Dedicated hardware has to be powered through idle hours as well.
  const hours = minutes / 60;
  const extra = watts - (state.off ? 0 : idle);
  const kwh = hours * extra / 1000;
  const power = fits ? cents(kwh * rate) : null;
  const idleHours = (runners * rates.runnerMinutes - minutes) / 60;
  const pcKwh = (hours * watts + idleHours * idle) / 1000;
  const pcPower = cents(pcKwh * rate);
  const hardware = cents(runners * state.buy);
  const amortized = cents(hardware / months);
  const gross = cents(minutes * rates.hosted);
  const credit = Math.min(gross, rates.allowance[state.plan]);

  const cost = {
    git: cents(gross - credit),
    rent: cents(runners * state.rent),
    buy: cents(amortized + pcPower),
    compute: fits ? cents(monthly + power) : null,
  };
  // Don't multiply a rounded monthly installment by the entire period.
  const total = {
    git: cents(cost.git * months),
    rent: cents(cost.rent * months),
    buy: cents(hardware + pcPower * months),
    compute: fits ? cents(cost.compute * months) : null,
  };
  const savings = key => fits ? cents(cost[key] - cost.compute) : null;
  return {
    runners, perDevice, devices, fits, bundle, monthly, hours, extra, kwh, power,
    idleHours, pcKwh, pcPower, hardware, amortized, gross, credit, cost, total, savings,
  };
}
