import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const repository = fileURLToPath(new URL("../../", import.meta.url));
const runtime = resolve(repository, "packages/ui/.runtime/pagination-contract");

function post(number) {
  return [
    "---",
    `title: "Contract post ${number}"`,
    `date: 2001-01-${String(number).padStart(2, "0")}T00:00:00Z`,
    "---",
    "",
    "Contract body.",
    "",
  ].join("\n");
}

async function buildFixture() {
  await rm(runtime, { recursive: true, force: true });
  const content = resolve(runtime, "content");
  const layouts = resolve(runtime, "layouts");
  await mkdir(resolve(content, "posts"), { recursive: true });
  await mkdir(resolve(content, "small"), { recursive: true });
  await mkdir(resolve(layouts, "small"), { recursive: true });
  await mkdir(resolve(layouts, "_default"), { recursive: true });
  for (let number = 1; number <= 25; number += 1) {
    await writeFile(resolve(content, "posts", `p${String(number).padStart(2, "0")}.md`), post(number));
  }
  for (let number = 1; number <= 3; number += 1) {
    await writeFile(resolve(content, "small", `s${number}.md`), post(number));
  }
  await writeFile(resolve(layouts, "_default", "single.html"), "{{ .Title }}\n");
  await writeFile(resolve(layouts, "_default", "list.html"), "{{ .Title }}\n");
  await writeFile(
    resolve(content, "small", "_index.md"),
    '---\ntitle: "Small section"\n---\n',
  );
  const pagination = '{{ partial "tmc-ui/pagination.html" (dict "paginator" $paginator "label" "Test pagination" "previousLabel" "Newer" "nextLabel" "Older") }}';
  await writeFile(
    resolve(layouts, "index.html"),
    `{{ $paginator := .Paginate .Site.RegularPages }}\n${pagination}\n`,
  );
  await writeFile(
    resolve(layouts, "small", "list.html"),
    `{{ $paginator := .Paginate .Pages }}\n${pagination}\n`,
  );
  await writeFile(
    resolve(runtime, "hugo.toml"),
    [
      'baseURL = "https://ui.example.test/"',
      'disableKinds = ["taxonomy", "term", "RSS", "sitemap", "robotsTXT", "404"]',
      "[pagination]",
      "  pagerSize = 10",
      "[[module.mounts]]",
      `source = ${JSON.stringify(resolve(repository, "packages/ui/hugo"))}`,
      'target = "layouts"',
      "[[module.mounts]]",
      'source = "layouts"',
      'target = "layouts"',
      "",
    ].join("\n"),
  );
  execFileSync("hugo", ["--source", runtime, "--destination", resolve(runtime, "public"), "--noBuildLock", "--panicOnWarning"], { stdio: "pipe" });
}

async function page(path) {
  return readFile(resolve(runtime, "public", path), "utf8");
}

test("Hugo pagination adapter renders the complete pager contract", async () => {
  try {
    await buildFixture();

    const first = await page("index.html");
    assert.match(first, /class="tmc-pagination"/);
    assert.match(first, /aria-label="Test pagination"/);
    assert.match(first, /<span class="tmc-pagination__direction is-disabled" aria-disabled="true">← Newer<\/span>/);
    assert.match(first, /<a class="tmc-pagination__direction" href="\/page\/2\/">Older →<\/a>/);
    assert.equal((first.match(/<a class="tmc-pagination__page/g) ?? []).length, 3);
    assert.match(first, /class="tmc-pagination__page is-current" href="\/" aria-current="page">1<\/a>/);

    const second = await page("page/2/index.html");
    assert.match(second, /<a class="tmc-pagination__direction" href="\/">← Newer<\/a>/);
    assert.match(second, /<a class="tmc-pagination__direction" href="\/page\/3\/">Older →<\/a>/);
    assert.match(second, /class="tmc-pagination__page is-current" href="\/page\/2\/" aria-current="page">2<\/a>/);

    const last = await page("page/3/index.html");
    assert.match(last, /<a class="tmc-pagination__direction" href="\/page\/2\/">← Newer<\/a>/);
    assert.match(last, /<span class="tmc-pagination__direction is-disabled" aria-disabled="true">Older →<\/span>/);

    assert.doesNotMatch(await page("small/index.html"), /tmc-pagination/);
  } finally {
    await rm(runtime, { recursive: true, force: true });
  }
});

test("a paginator without an accessible label fails the Hugo build", async () => {
  const directory = resolve(repository, "packages/ui/.runtime/pagination-missing-label");
  try {
    await rm(directory, { recursive: true, force: true });
    const content = resolve(directory, "content");
    const layouts = resolve(directory, "layouts");
    await mkdir(content, { recursive: true });
    await mkdir(resolve(layouts, "_default"), { recursive: true });
    for (let number = 1; number <= 11; number += 1) {
      await writeFile(resolve(content, `p${number}.md`), post(number));
    }
    await writeFile(resolve(layouts, "_default", "single.html"), "{{ .Title }}\n");
    await writeFile(resolve(layouts, "_default", "list.html"), "{{ .Title }}\n");
    for (const label of [null, "   "]) {
      const args = label === null
        ? '"paginator" $paginator'
        : `"paginator" $paginator "label" ${JSON.stringify(label)}`;
      await writeFile(
        resolve(layouts, "index.html"),
        `{{ $paginator := .Paginate .Site.RegularPages }}\n{{ partial "tmc-ui/pagination.html" (dict ${args}) }}\n`,
      );
    await writeFile(
      resolve(directory, "hugo.toml"),
      [
        'baseURL = "https://ui.example.test/"',
        'disableKinds = ["taxonomy", "term", "RSS", "sitemap", "robotsTXT", "404"]',
        "[pagination]",
        "  pagerSize = 10",
        "[[module.mounts]]",
        `source = ${JSON.stringify(resolve(repository, "packages/ui/hugo"))}`,
        'target = "layouts"',
        "[[module.mounts]]",
        'source = "layouts"',
        'target = "layouts"',
        "",
      ].join("\n"),
    );
      assert.throws(
        () => execFileSync("hugo", ["--source", directory, "--destination", resolve(directory, "public"), "--noBuildLock", "--panicOnWarning"], { stdio: "pipe" }),
        (error) => /label is required/.test(String(error.stderr)),
      );
    }
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test("pagination styles ship with the shared UI package", async () => {
  const source = await readFile(resolve(repository, "packages/ui/src/styles/pagination.css"), "utf8");
  assert.match(source, /\.tmc-pagination \{/);
  assert.match(source, /\.tmc-pagination__page\.is-current \{/);
  assert.match(source, /@media \(max-width: 620px\)/);
  const index = await readFile(resolve(repository, "packages/ui/src/styles/index.css"), "utf8");
  assert.match(index, /@import "\.\/pagination\.css";/);
  const built = await readFile(resolve(repository, "packages/ui/dist/styles/pagination.css"), "utf8");
  assert.match(built, /\.tmc-pagination \{/);
});
