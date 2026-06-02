#!/usr/bin/env node
/**
 * Extract translatable strings from a JSX/TSX/JS/TS file.
 *
 * Output (stdout): a JSON array of {start, end, kind, value} where:
 *   kind = "JSXText"     -> visible text between JSX tags
 *   kind = "StringLiteral" -> a string passed to a whitelisted JSX attribute
 * Offsets are CHARACTER offsets into the source, suitable for direct slicing.
 *
 * Whitelisted JSX attributes (case-insensitive, on any tag):
 *   alt, title, placeholder, label, summary,
 *   aria-label, aria-placeholder, aria-description, aria-roledescription
 *
 * NEVER extracted:
 *   - Identifiers, tag names, imports, exports
 *   - className, id, href, src, key, ref, style, data-*, on* handlers
 *   - String literals outside JSX attribute position
 *   - Strings inside expressions ({...}) — too risky to translate code
 *   - Comments
 */
const fs = require("fs");
const parser = require("@babel/parser");
const traverse = require("@babel/traverse").default;

const TRANSLATABLE_ATTRS = new Set([
  "alt", "title", "placeholder", "label", "summary",
  "aria-label", "aria-placeholder", "aria-description", "aria-roledescription",
]);

function main() {
  const path = process.argv[2];
  if (!path) {
    console.error("usage: extract_jsx.js <file>");
    process.exit(2);
  }
  const src = fs.readFileSync(path, "utf8");
  const isTs = /\.tsx?$/i.test(path);
  const ast = parser.parse(src, {
    sourceType: "module",
    allowReturnOutsideFunction: true,
    plugins: [
      "jsx",
      isTs ? "typescript" : "flow",
      "decorators-legacy",
      "classProperties",
      "classPrivateProperties",
      "classPrivateMethods",
      "objectRestSpread",
      "asyncGenerators",
      "dynamicImport",
      "optionalChaining",
      "nullishCoalescingOperator",
    ],
  });

  const out = [];

  traverse(ast, {
    JSXText(p) {
      const node = p.node;
      const text = node.value;
      if (!text || !text.trim()) return;
      out.push({
        start: node.start,
        end: node.end,
        kind: "JSXText",
        value: text,
      });
    },
    JSXAttribute(p) {
      const node = p.node;
      if (!node.name) return;
      const name = (node.name.name || "").toString().toLowerCase();
      if (!TRANSLATABLE_ATTRS.has(name)) return;
      const v = node.value;
      if (!v) return;
      // Plain string literal: title="Hello"
      if (v.type === "StringLiteral") {
        if (!v.value || !v.value.trim()) return;
        out.push({
          start: v.start,
          end: v.end,
          kind: "StringLiteral",
          value: v.value,
        });
        return;
      }
      // JSX expression container: title={"Hello"}  -> only a bare StringLiteral.
      if (v.type === "JSXExpressionContainer" && v.expression && v.expression.type === "StringLiteral") {
        const lit = v.expression;
        if (!lit.value || !lit.value.trim()) return;
        out.push({
          start: lit.start,
          end: lit.end,
          kind: "StringLiteral",
          value: lit.value,
        });
      }
      // Anything else (variables, template literals, function calls, ternaries)
      // is left alone -- translating runtime expressions would break code.
    },
  });

  // Sort ascending; the Python side splices back from high to low.
  out.sort((a, b) => a.start - b.start);
  process.stdout.write(JSON.stringify(out));
}

main();
