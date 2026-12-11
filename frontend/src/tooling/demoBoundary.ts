// Boundary checker for the public demo (src/demo). It reads source text and
// reports what the demo may not do. It is a tripwire, not a sandbox: direct use
// is caught, and aliasing a global into a variable is not. The bundle scan is
// the second net.

import ts from "typescript";

export type RuleId =
  | "import"
  | "dynamic-import"
  | "network"
  | "global-indirection"
  | "storage"
  | "injection"
  | "clipboard"
  | "credential";

export interface Violation {
  rule: RuleId;
  line: number;
  detail: string;
}

const DEMO_DIR = ["src", "demo"];
const FETCH_FILES = new Set(["src/demo/client.ts", "src/demo/client.test.ts"]);
const CLIPBOARD_FILE = "src/demo/copyText.ts";
const PACKAGES = new Set(["react", "react/jsx-runtime", "react-dom/client", "zod"]);
const TEST_PACKAGES = new Set(["vitest", "@testing-library/react", "@testing-library/user-event"]);
const NETWORK_GLOBALS = new Set(["XMLHttpRequest", "WebSocket", "EventSource"]);
const STORAGE_GLOBALS = new Set(["localStorage", "sessionStorage", "indexedDB", "cookieStore"]);
const GLOBAL_OBJECTS = new Set(["window", "globalThis", "self"]);
const INJECTION_PROPERTIES = new Set([
  "innerHTML",
  "outerHTML",
  "insertAdjacentHTML",
  "dangerouslySetInnerHTML",
]);
const CREDENTIAL_TEXT = /^\s*(authorization|proxy-authorization|x-api-key)\s*$|^\s*bearer\b/i;

const isTestFile = (file: string): boolean => /\.test\.tsx?$/.test(file);

function staysInsideDemo(fromFile: string, specifier: string): boolean {
  const parts = fromFile.split("/").slice(0, -1);
  for (const segment of specifier.split("/")) {
    if (segment === "" || segment === ".") continue;
    if (segment === "..") {
      if (parts.length === 0) return false;
      parts.pop();
    } else {
      parts.push(segment);
    }
  }
  return parts.length >= 2 && parts[0] === DEMO_DIR[0] && parts[1] === DEMO_DIR[1];
}

function specifierProblem(file: string, specifier: string): string | null {
  if (specifier.startsWith(".")) {
    return staysInsideDemo(file, specifier) ? null : "leaves src/demo";
  }
  if (PACKAGES.has(specifier)) return null;
  if (isTestFile(file) && TEST_PACKAGES.has(specifier)) return null;
  return "is not on the list of allowed modules";
}

function isGlobalReference(node: ts.Identifier): boolean {
  const parent = node.parent;
  if (ts.isShorthandPropertyAssignment(parent)) return true;
  if (ts.isPropertyAccessExpression(parent) && parent.name === node) return false;
  if (ts.isQualifiedName(parent) && parent.right === node) return false;
  if ("name" in parent && (parent as { name?: ts.Node }).name === node) return false;
  return true;
}

export function checkDemoSource(fileName: string, text: string): Violation[] {
  const kind = fileName.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const source = ts.createSourceFile(fileName, text, ts.ScriptTarget.Latest, true, kind);
  const found: Violation[] = [];

  const add = (node: ts.Node, rule: RuleId, detail: string): void => {
    const { line } = source.getLineAndCharacterOfPosition(node.getStart(source));
    found.push({ rule, line: line + 1, detail });
  };

  const checkGlobal = (node: ts.Node, name: string): void => {
    if (name === "fetch") {
      if (!FETCH_FILES.has(fileName)) add(node, "network", "fetch outside client.ts");
    } else if (NETWORK_GLOBALS.has(name)) {
      add(node, "network", name);
    } else if (STORAGE_GLOBALS.has(name)) {
      add(node, "storage", name);
    } else if (name === "eval" || name === "Function") {
      add(node, "injection", name);
    } else if (name === "require") {
      add(node, "dynamic-import", "require");
    }
  };

  const checkProperty = (node: ts.PropertyAccessExpression): void => {
    const name = node.name.text;
    const receiver = node.expression;
    const receiverText = receiver.getText(source);
    if (ts.isIdentifier(receiver) && GLOBAL_OBJECTS.has(receiver.text)) {
      checkGlobal(node.name, name);
    }
    if (INJECTION_PROPERTIES.has(name)) {
      add(node.name, "injection", name);
    } else if (name === "cookie" && /(^|\.)document$/.test(receiverText)) {
      add(node.name, "storage", "document.cookie");
    } else if (name === "write" && receiverText === "document") {
      add(node.name, "injection", "document.write");
    } else if (name === "sendBeacon") {
      add(node.name, "network", "sendBeacon");
    } else if (name === "clipboard" && fileName !== CLIPBOARD_FILE) {
      add(node.name, "clipboard", "clipboard outside copyText.ts");
    }
  };

  const visit = (node: ts.Node): void => {
    if (
      (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) &&
      node.moduleSpecifier &&
      ts.isStringLiteral(node.moduleSpecifier)
    ) {
      const problem = specifierProblem(fileName, node.moduleSpecifier.text);
      if (problem !== null) add(node, "import", `${node.moduleSpecifier.text} ${problem}`);
    } else if (ts.isImportEqualsDeclaration(node) && ts.isExternalModuleReference(node.moduleReference)) {
      add(node, "import", "import = require");
    } else if (ts.isCallExpression(node)) {
      if (node.expression.kind === ts.SyntaxKind.ImportKeyword) {
        add(node, "dynamic-import", "import()");
      }
      const callee = node.expression;
      if (
        ts.isIdentifier(callee) &&
        (callee.text === "setTimeout" || callee.text === "setInterval") &&
        node.arguments.length > 0 &&
        ts.isStringLiteralLike(node.arguments[0])
      ) {
        add(node, "injection", "string passed to a timer");
      }
    } else if (ts.isPropertyAccessExpression(node)) {
      checkProperty(node);
    } else if (ts.isElementAccessExpression(node)) {
      if (ts.isIdentifier(node.expression) && GLOBAL_OBJECTS.has(node.expression.text)) {
        add(node, "global-indirection", `${node.expression.text}[...]`);
      }
    } else if (ts.isIdentifier(node)) {
      if (isGlobalReference(node)) checkGlobal(node, node.text);
    } else if (ts.isJsxAttribute(node)) {
      if (node.name.getText(source) === "dangerouslySetInnerHTML") {
        add(node, "injection", "dangerouslySetInnerHTML");
      }
    } else if (ts.isStringLiteralLike(node) || ts.isTemplateHead(node)) {
      if (CREDENTIAL_TEXT.test(node.text)) add(node, "credential", "credential header or scheme");
    }
    ts.forEachChild(node, visit);
  };

  visit(source);
  return found;
}
