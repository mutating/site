// Strip floating-point noise at half cents before rounding either estimate.
export const cents = value => Math.round(Number((value * 100).toPrecision(15))) / 100;

// Some numeric keyboards send a comma even when the browser silently drops it.
// Keep the original min/max/step rules on a detached number input.
export function decimalReader(field) {
  const number = field.cloneNode();
  number.required = true;
  field.type = 'text';
  function read() {
    number.max = field.max;
    number.value = field.value.trim().replace(',', '.').replace(/(\d)\.$/, '$1');
    field.setCustomValidity(number.validationMessage);
    return number.valueAsNumber;
  }

  // Preserve keyboard stepping when a decimal keyboard uses text input.
  field.addEventListener('keydown', event => {
    if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
    const value = read();
    if (!number.validity.valid) return;
    event.preventDefault();
    const step = event.key === 'ArrowUp' ? 1 : -1;
    if (number.step === 'any') {
      // Keep 1.15 − 1 from exposing binary rounding noise in the field.
      number.valueAsNumber = Math.max(0, Number((value + step).toFixed(12)));
    } else number.stepUp(step);
    field.value = number.value;
    field.dispatchEvent(new Event('input', { bubbles: true }));
  });
  return read;
}
