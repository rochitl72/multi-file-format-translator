# JSX/TSX extractor

A small Node.js helper that uses `@babel/parser` and `@babel/traverse` to
extract only the **translatable** strings from a JSX/TSX/JS/TS file:

- text content between JSX tags (`JSXText`)
- string literals passed to a fixed whitelist of UI props
  (`alt`, `title`, `placeholder`, `label`, `summary`, `aria-label`, …)

## Setup

```bash
cd tools
npm install
```

## Usage

```bash
node extract_jsx.js path/to/Component.tsx
# -> JSON array on stdout: [{start,end,kind,value}, ...]
```

The Python `JsxHandler` calls this script automatically.
