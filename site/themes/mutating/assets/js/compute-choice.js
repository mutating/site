// The room and the floating switch select the same two sets of live sections.
// Keep their DOM nodes mounted so inputs and the billing period survive switches.
export function initComputeChoice(root, motion) {
  const choice = root.querySelector('.compute-choice');
  if (!choice) return;

  const dock = root.querySelector('.compute-dock');
  const outline = root.querySelector('.compute-branch__outline');
  const wire = choice.querySelector('.compute-wire');
  const team = root.querySelector('#team');
  const office = root.querySelector('#office');
  const calculator = root.querySelector('#calculator');
  const pricing = root.querySelector('#pricing');
  const pricingLink = pricing.querySelector('a.section-index');
  const controls = pricing.querySelector('[data-pricing-controls]');
  const afterBranch = root.querySelector('#electricity');
  const header = document.querySelector('.tmc-header-shell');
  const sections = {
    personal: [calculator],
    organization: [team, office],
  };
  const picks = choice.querySelectorAll('[data-pick]');
  const switches = dock.querySelectorAll('[data-audience]');
  const steps = root.querySelectorAll('.compute-step');
  let selected;
  let transition;

  // Without JavaScript the static team description and both price lists stay available.
  pricing.hidden = team.hidden = true;
  choice.hidden = false;
  numberSections();

  // Make the number part of the link's accessible name and selectable text.
  function numberSections() {
    let position = 0;
    for (const step of steps) {
      if (step.closest('[hidden]')) continue;
      const number = String(++position).padStart(2, '0');
      if (step.textContent !== number) step.textContent = number;
    }
  }

  const headerBottom = () => Math.max(0, header?.getBoundingClientRect().bottom || 0);
  const clearance = () => headerBottom() + 22;

  function align(element, focus = false) {
    const top = scrollY + element.getBoundingClientRect().top - clearance();
    window.scrollTo({ top, behavior: 'instant' });
    if (focus) {
      element.tabIndex = -1;
      element.focus({ preventScroll: true });
    }
  }

  function markSelection(type) {
    for (const button of picks) button.setAttribute('aria-pressed', String(button.dataset.pick === type));
    for (const button of switches) button.setAttribute('aria-pressed', String(button.dataset.audience === type));
  }

  function updateDock() {
    if (!selected) return;
    const height = dock.offsetHeight;
    const fadeDistance = height * 1.5;
    const entry = 1 - smooth(part(choice.getBoundingClientRect().bottom, 0, fadeDistance));
    // The rising outline touches the bottom of the dock first.
    const dockBottom = dock.offsetTop + height;
    const remaining = smooth(part(outline.getBoundingClientRect().bottom - dockBottom, 0, fadeDistance));
    const opacity = Math.min(entry, remaining);
    dock.style.setProperty('--dock-entry', entry);
    dock.style.opacity = opacity;
    dock.style.visibility = opacity ? '' : 'hidden';
    // During the fade, a nearly invisible switch must not intercept taps on the example.
    dock.toggleAttribute('inert', opacity < .5);
  }
  window.addEventListener('scroll', updateDock, { passive: true });

  // The pulse and the faint line follow the same curve. Keep it on the outgoing
  // arrow until the old branch has folded, even if the next button is pressed.
  function layoutChoice() {
    if (!selected) return;
    updateDock();
    const arrow = choice.querySelector(`[data-pick="${selected}"] .compute-room__arrow`);
    const tip = arrow.getBoundingClientRect();
    const room = choice.getBoundingClientRect();
    const frame = outline.getBoundingClientRect();
    const x = tip.left + tip.width / 2 - room.left;
    const y = tip.top + tip.height / 2;
    const gap = frame.top - y;
    const mid = frame.left + frame.width / 2 - room.left;
    const path = `M${x} ${arrow.offsetHeight / 2} C${x} ${gap * .7} ${mid} ${gap * .36} ${mid} ${gap}`;
    wire.style.top = `${y - room.top}px`;
    wire.style.height = `${gap}px`;
    for (const line of wire.querySelectorAll('path')) line.setAttribute('d', path);
  }
  if ('ResizeObserver' in window) {
    new ResizeObserver(layoutChoice).observe(choice, { box: 'border-box' });
    const dockObserver = new ResizeObserver(updateDock);
    dockObserver.observe(outline, { box: 'border-box' });
    dockObserver.observe(dock, { box: 'border-box' });
    window.addEventListener('resize', updateDock);
  } else {
    window.addEventListener('resize', layoutChoice);
  }

  function show(type) {
    // An explicit branch link must not reopen the hidden pool on reload.
    if (selected && selected !== type) {
      if (location.hash === '#pricing-' + selected) {
        history.replaceState(history.state, '', '#pricing-' + type);
      } else if (sections[selected].some(section => location.hash === '#' + section.id)) {
        history.replaceState(history.state, '', '#' + sections[type][0].id);
      }
    }
    selected = type;
    calculator.hidden = type !== 'personal';
    team.hidden = office.hidden = type !== 'organization';
    pricing.hidden = dock.hidden = outline.hidden = false;
    pricingLink.setAttribute('href', '#pricing-' + type);
    numberSections();
    root.dispatchEvent(new CustomEvent('compute:pool', { detail: type }));
    layoutChoice();
  }

  // From the dock keep the equivalent example or price list in view.
  function currentStage() {
    const point = clearance() + Math.min(230, innerHeight * .28);
    if (pricing.getBoundingClientRect().top <= point) return pricing;
    return !office.hidden && office.getBoundingClientRect().top <= point ? office : null;
  }

  function choose(type, fromDock = false) {
    if (transition) return transition.pick(type, fromDock);
    // Loading the newly visible artwork must not pull us back to #selection.
    window.__tmcAnchorAlignmentInterrupted = true;
    const replay = type === selected;
    if (replay && (fromDock || motion.matches)) return align(sections[type][0], !fromDock);
    const previous = selected;
    const stage = fromDock && previous ? currentStage() : null;
    const top = stage === pricing ? controls.getBoundingClientRect().top : 0;
    const pinControls = stage === pricing && top >= headerBottom() && top < innerHeight - dock.offsetHeight;

    function changePool() {
      show(type);
      if (pinControls) {
        window.scrollBy({ top: controls.getBoundingClientRect().top - top, behavior: 'instant' });
      } else if (stage) {
        align(stage === office ? calculator : pricing);
      }
    }

    // Don't scroll through the whole page if the dock is used outside either path.
    const oldPanel = previous && (stage || sections[previous][0]).getBoundingClientRect();
    const outside = fromDock && oldPanel && (oldPanel.bottom < headerBottom() || choice.getBoundingClientRect().top > innerHeight);
    if (motion.matches || outside) {
      markSelection(type);
      changePool();
      if (!stage) align(sections[type][0], !fromDock);
      return;
    }

    function pulseFor(pool, previousTop) {
      const branch = [...sections[pool], pricing];
      const destination = stage ? scrollY : scrollY + branch[0].getBoundingClientRect().top - clearance();
      const pulse = preparePulse({ root, choice, wire, fromRoom: !stage, branch, outline, afterBranch, previousTop, replay });
      return { destination, pulse };
    }

    // Meet near the bottom of the room so the returning light is visible even
    // when the old panel initially starts below the fold.
    const meetingPoint = previous && !stage
      ? scrollY + oldPanel.top - Math.max(clearance() + 200, innerHeight * .55)
      : scrollY;
    const panel = previous ? pulseFor(previous) : null;
    if (!replay) markSelection(type);
    const { cancel, move } = playChoice({
      motion, panel, meetingPoint, local: Boolean(stage), replay,
      open() {
        const previousTop = selected ? undefined : afterBranch.getBoundingClientRect().top;
        changePool();
        return pulseFor(type, previousTop);
      },
      finish(completed) {
        transition = null;
        if (selected !== type) changePool();
        if (completed && !stage) align(sections[type][0], !fromDock);
      },
    });
    transition = {
      cancel,
      pick(next, viaDock) {
        // A highlight leaves the whole panel open, regardless of its progress.
        if (replay) {
          cancel();
          return choose(next, viaDock);
        }
        if (next === type) return;
        type = next;
        fromDock = viaDock;
        markSelection(type);
        move(type === selected);
      },
    };
  }

  for (const button of picks) button.addEventListener('click', () => choose(button.dataset.pick));
  for (const button of switches) {
    button.addEventListener('click', () => choose(button.dataset.audience, true));
  }
  function returnToChoice(event) {
    window.__tmcAnchorAlignmentInterrupted = true;
    transition?.cancel();
    align(choice);
    const button = choice.querySelector('[aria-pressed="true"]') || picks[0];
    // Firefox reports a click count of one even for links activated with Enter.
    const keyboard = event?.detail === 0 || event?.currentTarget.matches(':focus-visible');
    button.focus({ preventScroll: true });
    if (keyboard) {
      const overflow = button.getBoundingClientRect().bottom + 8 - innerHeight;
      if (overflow > 0) window.scrollBy({ top: overflow, behavior: 'instant' });
    }
  }
  dock.querySelector('.compute-dock__return').addEventListener('click', returnToChoice);

  // A prices link must never jump past a still-unanswered question.
  root.querySelectorAll('a[href="#pricing"]').forEach(link => {
    link.addEventListener('click', event => {
      if (selected || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      returnToChoice(event);
    });
  });
  function followAnchor() {
    transition?.cancel();
    if (location.hash === '#pricing' && !selected) {
      // The site realigns the current hash as fonts and images finish loading.
      history.replaceState(history.state, '', '#selection');
      returnToChoice();
      return;
    }
    for (const [type, panels] of Object.entries(sections)) {
      const target = location.hash === '#pricing-' + type
        ? pricing
        : panels.find(section => '#' + section.id === location.hash);
      if (target && selected !== type) {
        markSelection(type);
        show(type);
        align(target);
      }
    }
  }
  window.addEventListener('hashchange', followAnchor);
  followAnchor();
}

const part = (t, start, end) => Math.min(1, Math.max(0, (t - start) / (end - start)));
const smooth = t => t * t * (3 - 2 * t);
const out = t => 1 - (1 - t) ** 3;

function preparePulse({ root, choice, wire, fromRoom, branch, outline, afterBranch, previousTop, replay }) {
  const pulse = choice.querySelector('.compute-pulse');
  const line = wire.querySelector('.compute-wire__line');
  const glow = wire.querySelector('.compute-wire__glow');
  const paths = glow.querySelectorAll('path');
  const edge = pulse.querySelector('.compute-pulse__edge');
  const rim = pulse.querySelector('.compute-pulse__rim');
  // The moving glow and the resting outline share the same bounds.
  const panels = branch.map(element => ({ element, rect: element.getBoundingClientRect() }));
  const first = panels[0].rect;
  const { left, top, width, height } = outline.getBoundingClientRect();
  const padding = first.left - left;
  const initial = previousTop !== undefined;
  const radius = parseFloat(getComputedStyle(outline).borderTopLeftRadius);
  const edgeScale = (width - 2 * radius) / width;
  const oldOffset = initial ? previousTop - afterBranch.getBoundingClientRect().top : 0;
  const travel = Math.min(height, innerHeight) * .32;
  const offset = top - choice.getBoundingClientRect().top;
  // Below the room, fold toward a point inside the visible part of this example.
  const pivot = fromRoom ? 0 : Math.max(0, Math.min(height, innerHeight * .42 - top));
  glow.style.display = fromRoom ? 'inline' : '';
  pulse.style.insetInline = `${-padding}px`;
  pulse.style.top = `${offset}px`;
  pulse.style.height = `${height}px`;
  edge.hidden = !fromRoom;
  rim.style.borderRadius = `${radius}px`;
  root.dataset.opening = replay ? 'replay' : initial ? 'initial' : 'switch';
  if (!replay) {
    for (const element of branch) element.setAttribute('data-unfolding', '');
  }
  pulse.hidden = false;

  function draw(progress) {
    const t = fromRoom ? progress : .25 + progress * .75;
    if (initial) {
      const exit = smooth(part(t, 0, .46));
      afterBranch.style.opacity = 1 - exit;
      afterBranch.style.transform = exit < 1 ? `translateY(${oldOffset + travel * exit}px)` : '';
    }
    if (fromRoom) {
      const run = smooth(part(t, 0, .26));
      paths.forEach((line, index) => {
        line.style.strokeDashoffset = (index === 2 ? .095 : 1) - run;
      });
      // Keep the connection visible until the outline reaches the pricing footer.
      glow.style.opacity = smooth(part(t, 0, .075)) * (1 - smooth(part(t, .76, 1)));
    }

    // Scale the glow on its own layer. Keep text at full size behind the reveal.
    const w = out(part(t, .25, .58));
    edge.style.transform = `scaleX(${w * edgeScale})`;
    edge.style.opacity = 1 - part(t, .63, .88);
    if (replay) {
      // Trace the existing frame down its sides without sweeping a line over the text.
      const trace = smooth(part(t, .46, .82));
      rim.style.clipPath = `inset(-24px -24px ${height - (height + 24) * trace}px)`;
      rim.style.opacity = part(t, .46, .55) * (1 - part(t, .82, 1));
      return;
    }
    // Grow the frame without squashing the horizontal strokes of the long outline.
    const h = smooth(part(t, .28, .83) ** 2);
    const shift = (1 - h) * pivot;
    rim.style.height = `${h * height}px`;
    rim.style.transform = `translateY(${shift}px) scaleX(${w})`;
    // Crossfade only once the frame is full size. Reverse the handoff on close.
    const settled = part(t, .84, 1);
    rim.style.opacity = part(t, .30, .43) * (1 - settled);
    line.style.opacity = outline.style.opacity = settled;

    // Express the same moving rectangle in each section's own coordinates.
    const upper = top + shift;
    const lower = upper + height * h;
    const side = (1 - w) * width / 2 - padding;
    for (const { element, rect } of panels) {
      element.style.clipPath = `inset(${upper - rect.top}px ${side}px ${rect.bottom - lower}px round ${radius}px)`;
    }
  }

  function clear() {
    pulse.hidden = true;
    glow.style.display = '';
    root.removeAttribute('data-opening');
    rim.style.height = rim.style.transform = '';
    if (replay) {
      rim.style.clipPath = '';
      return;
    }
    line.style.opacity = outline.style.opacity = '';
    for (const element of branch) {
      element.style.clipPath = '';
      element.removeAttribute('data-unfolding');
    }
    if (initial) {
      afterBranch.style.opacity = afterBranch.style.transform = '';
    }
  }
  return { draw, clear };
}

function playChoice({ motion, panel, meetingPoint, local, replay, open, finish }) {
  const events = new AbortController();
  const closing = panel && !replay;
  const closeTime = local ? 230 : 550;
  const openTime = local ? 340 : closing ? 720 : 860;
  let frame, last, start, destination, from, to, duration, elapsed;
  let progress = closing ? 1 : 0;

  // Reverse in place if the user changes their mind partway through a fold.
  function move(opening) {
    start = scrollY;
    destination = opening ? panel.destination : meetingPoint;
    from = progress;
    to = opening ? 1 : 0;
    elapsed = 0;
    // On the first click let the arrow turn before bringing in the content.
    duration = panel ? Math.abs(to - from) * (opening ? openTime : closeTime) : 215;
  }
  move(replay);
  panel?.pulse.draw(progress);

  function stop(completed = false) {
    events.abort();
    cancelAnimationFrame(frame);
    panel?.pulse.clear();
    finish(completed);
  }
  function tick(now) {
    // A slow layout or paint should not fast-forward the pulse on the next frame.
    elapsed += Math.min(now - (last ?? now), 32);
    last = now;
    const t = duration ? Math.min(1, elapsed / duration) : 1;
    if (destination !== start) {
      window.scrollTo({ top: start + (destination - start) * smooth(t), behavior: 'instant' });
    }
    progress = from + (to - from) * t;
    panel?.pulse.draw(progress);
    if (t === 1) {
      if (to === 1) return stop(true);
      // Swap while both panels are fully clipped, in a single frame.
      panel?.pulse.clear();
      panel = open();
      panel.pulse.draw(0);
      move(true);
    }
    frame = requestAnimationFrame(tick);
  }
  // Give control back immediately on manual scroll, another selection or a resize.
  const cancel = () => stop();
  const options = { signal: events.signal, passive: true };
  window.addEventListener('wheel', cancel, options);
  window.addEventListener('touchmove', cancel, options);
  function onInput(event) {
    const activation = event.type === 'pointerdown' || event.key === 'Enter' || event.key === ' ';
    if (activation && event.target.closest?.('[data-pick], [data-audience]')) return;
    cancel();
  }
  window.addEventListener('pointerdown', onInput, options);
  window.addEventListener('keydown', onInput, options);
  const initialWidth = innerWidth;
  window.addEventListener('resize', () => {
    if (initialWidth !== innerWidth) cancel();
  }, options);
  motion.addEventListener('change', cancel, options);
  document.addEventListener('visibilitychange', cancel, options);
  frame = requestAnimationFrame(tick);
  return { cancel, move };
}
