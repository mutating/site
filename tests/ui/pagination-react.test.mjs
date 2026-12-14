import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Pagination } from "@mutating/ui/react";

const labels = {
  navigation: "Страница",
  previous: "Назад",
  next: "Далее",
  page: "Страница",
};

const render = (props = {}) => renderToStaticMarkup(createElement(Pagination, {
  page: 3,
  pages: 10,
  onPageChange: () => {},
  labels,
  ...props,
}));

test("React pagination renders the five-page window and accessible labels", () => {
  const html = render({ page: 10, pages: 20, range: "91–100 из 200", formatNumber: (value) => value.toLocaleString("ru-RU") });
  assert.match(html, /^<nav class="tmc-pagination-bar" aria-label="Страница">/);
  assert.match(html, /<span aria-live="polite">91–100 из 200<\/span>/);
  assert.equal((html.match(/aria-label="Страница \d+"/g) ?? []).length, 5);
  assert.match(html, /aria-label="Страница 10" aria-current="page"/);
  assert.match(html, /aria-label="Назад"/);
  assert.match(html, /aria-label="Далее"/);
  assert.match(html, /type="button"/);
});

test("React pagination clamps the window and disables the edges", () => {
  const first = render({ page: 1, pages: 10 });
  assert.match(first, /aria-label="Назад" disabled=""/);
  assert.doesNotMatch(first, /aria-label="Далее" disabled=""/);
  assert.equal((first.match(/aria-label="Страница \d+"/g) ?? []).length, 5);
  assert.match(first, /aria-label="Страница 1" aria-current="page"/);

  const last = render({ page: 10, pages: 10 });
  assert.match(last, /aria-label="Далее" disabled=""/);
  assert.doesNotMatch(last, /aria-label="Назад" disabled=""/);
  assert.match(last, /aria-label="Страница 10" aria-current="page"/);

  const single = render({ page: 1, pages: 1 });
  assert.equal((single.match(/aria-label="Страница \d+"/g) ?? []).length, 1);
  assert.equal((single.match(/disabled=""/g) ?? []).length, 2);

  const outside = render({ page: 20, pages: 10 });
  assert.doesNotMatch(outside, /aria-current/);
  assert.match(outside, /aria-label="Далее" disabled=""/);
});

test("React pagination marks each paused button as unavailable without blurring it", () => {
  const paused = render({ onPageChange: null });
  assert.equal((paused.match(/<button [^>]*aria-disabled="true"/g) ?? []).length, 7);
  assert.doesNotMatch(paused, / disabled=""/);
  assert.doesNotMatch(render(), /aria-disabled/);
});

test("React pagination accepts a custom window, format and skin", () => {
  const html = render({
    page: 5,
    pages: 10,
    windowSize: 3,
    formatNumber: (value) => String(value).padStart(2, "0"),
    className: "pagination connected-pagination",
    buttonClassName: "button secondary compact",
  });
  assert.match(html, /class="pagination connected-pagination"/);
  assert.equal((html.match(/class="button secondary compact"/g) ?? []).length, 5);
  assert.match(html, /aria-label="Страница 04"/);
  assert.match(html, /aria-label="Страница 05" aria-current="page"/);
  assert.match(html, /aria-label="Страница 06"/);
  assert.doesNotMatch(html, /aria-label="Страница 03"/);
  assert.doesNotMatch(html, /aria-label="Страница 07"/);
});

test("React pagination omits the range when it is not supplied", () => {
  const html = render();
  assert.doesNotMatch(html, /aria-live/);
});
