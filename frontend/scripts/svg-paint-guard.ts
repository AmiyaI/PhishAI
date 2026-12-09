// A source-level lint of an SVG component's JSX: an ALLOWLIST OF FORMS, failing closed. A paint
// (`fill`, `stroke`, `stop-color`, ... on any element or component, or in a style object) may
// only be written in one of these forms, and anything else is reported with the form to use:
//
//   1. a string literal from the allowlist: none, currentColor and the other colourless
//      keywords, `var(--token)` with no fallback, `url(#id)`;
//   2. `undefined` or `null`, and `a ? b : c`, `a && b`, `a || b`, `a ?? b` of paints in these forms;
//   3. a reference built in place as `url(#${id}-name)`, or by a helper declared in the file as
//      `const ref = (name) => \`url(#${id}-${name})\`` and called as `ref('name')`;
//   4. a member read with a literal key of a token table: a module level
//      `const TOKENS = { ... } as const` (or `Object.freeze({ ... })`) whose values are all
//      literals, and which the file never writes to, aliases or passes anywhere;
//   5. a destructured parameter of a component, named as the paint is (`{ stroke }`), whose
//      default is in these forms (what is passed is a paint attribute at each call, checked there).
//
// Spreads (`{...x}`) are inline object literals checked key by key, or an object that carries
// no paint and no style at all (a helper's or a constant's return, never written to).
// What this proves: the source writes no colour of its own in those places. It does not read
// the rendered page; that is src/progression/badges/paint.test.tsx, which renders every badge
// the site ships and checks the markup itself (docs/design-rules.md, B4).
import ts from 'typescript'

/** The attributes (and style properties) that paint, compared without case or dashes: `stop-color` is `stopcolor`. */
const PAINTS = new Set(['fill', 'stroke', 'stopcolor', 'floodcolor', 'lightingcolor', 'color'])
const isPaint = (name: string) => PAINTS.has(name.replace(/-/g, '').toLowerCase())

const ALLOWED_KEYWORD = /^(?:none|currentcolor|transparent|inherit|initial|unset|revert|revert-layer|context-fill|context-stroke)$/i
/** A reference to a gradient or filter the badge defines, or a theme token with no fallback (a fallback could be a colour of its own). */
const ALLOWED_REFERENCE = /^(?:url\(#[\w-]+\)|var\(--[\w-]+\))$/
const allowed = (text: string) => ALLOWED_KEYWORD.test(text.trim()) || ALLOWED_REFERENCE.test(text.trim())

type Context = { source: ts.SourceFile }

const FORMS = 'a string from the allowlist (none, currentColor, var(--token), url(#id)), url(#${id}-name) or a ref() helper that builds it, a read of an `as const` token table, or a component\'s destructured paint prop'

const report = (node: ts.Node, context: Context, why: string) => {
  const { line } = context.source.getLineAndCharacterOfPosition(node.getStart(context.source))
  return `${context.source.fileName}:${String(line + 1)} ${node.getText(context.source)} — ${why}`
}

function nameOf(name: ts.PropertyName | ts.JsxAttributeName | ts.BindingName): string | null {
  if (ts.isIdentifier(name) || ts.isStringLiteral(name) || ts.isNoSubstitutionTemplateLiteral(name) || ts.isNumericLiteral(name)) return name.text
  if (ts.isJsxNamespacedName(name)) return `${name.namespace.text}:${name.name.text}`
  // A computed key that is a literal (`['fill']`) names its property as plainly as a bare one does; any other is not known until run time.
  if (ts.isComputedPropertyName(name)) {
    const key = unwrap(name.expression)
    return ts.isStringLiteral(key) || ts.isNoSubstitutionTemplateLiteral(key) || ts.isNumericLiteral(key) ? key.text : null
  }
  return null
}

/** Parentheses and `as const` only: every other assertion (a cast through unknown, a satisfies) is a form this lint does not read through. */
function unwrap(expression: ts.Expression): ts.Expression {
  if (ts.isParenthesizedExpression(expression)) return unwrap(expression.expression)
  if (ts.isAsExpression(expression) && ts.isTypeReferenceNode(expression.type) && expression.type.typeName.getText() === 'const') return unwrap(expression.expression)
  return expression
}

const isNothing = (node: ts.Expression) => node.kind === ts.SyntaxKind.NullKeyword || (ts.isIdentifier(node) && node.text === 'undefined')

/** Where a binding holds: the block, module or function (for its parameters) around it. */
function scopeOf(binding: ts.Node): ts.Node {
  let current = binding.parent
  while (!ts.isBlock(current) && !ts.isSourceFile(current) && !ts.isFunctionLike(current)) current = current.parent
  return current
}

/** The declaration an identifier names in this file: the binding of that name in the innermost scope that holds the identifier. */
function declarationOf(identifier: ts.Identifier, context: Context): ts.Node | null {
  let found: ts.Node | null = null
  let span = Infinity
  const visit = (node: ts.Node) => {
    const binds =
      ((ts.isVariableDeclaration(node) || ts.isParameter(node) || ts.isBindingElement(node)) && ts.isIdentifier(node.name) && node.name.text === identifier.text) ||
      (ts.isFunctionDeclaration(node) && node.name?.text === identifier.text)
    if (binds) {
      const scope = scopeOf(node)
      if (scope.pos <= identifier.pos && identifier.end <= scope.end && scope.end - scope.pos < span) {
        span = scope.end - scope.pos
        found = node
      }
    }
    ts.forEachChild(node, visit)
  }
  visit(context.source)
  return found
}

const isConst = (declaration: ts.VariableDeclaration) => ts.isVariableDeclarationList(declaration.parent) && (declaration.parent.flags & ts.NodeFlags.Const) !== 0

/** Every other place `declaration`'s name is used in the file (the same binding, not a shadow). */
function usesOf(declaration: ts.VariableDeclaration, context: Context): ts.Identifier[] {
  const name = declaration.name
  if (!ts.isIdentifier(name)) return []
  const found: ts.Identifier[] = []
  const visit = (node: ts.Node) => {
    if (ts.isIdentifier(node) && node.text === name.text && node !== name && !(ts.isPropertyAccessExpression(node.parent) && node.parent.name === node) && !(ts.isPropertyAssignment(node.parent) && node.parent.name === node)) {
      if (declarationOf(node, context) === declaration) found.push(node)
    }
    ts.forEachChild(node, visit)
  }
  visit(context.source)
  return found
}

/** Whether a read or write of a property: the access is the target of an assignment, an update or a delete. */
function isWrite(access: ts.Node): boolean {
  const parent = access.parent
  if (ts.isBinaryExpression(parent)) return parent.left === access && parent.operatorToken.kind >= ts.SyntaxKind.FirstAssignment && parent.operatorToken.kind <= ts.SyntaxKind.LastAssignment
  if (ts.isPrefixUnaryExpression(parent) || ts.isPostfixUnaryExpression(parent)) return parent.operator === ts.SyntaxKind.PlusPlusToken || parent.operator === ts.SyntaxKind.MinusMinusToken
  if (ts.isDeleteExpression(parent)) return true
  // A destructuring assignment target, `[a.b] = ...` or `({ x: a.b } = ...)`, or a for-in/of target.
  if (ts.isArrayLiteralExpression(parent) || ts.isPropertyAssignment(parent) || ts.isShorthandPropertyAssignment(parent) || ts.isSpreadElement(parent) || ts.isSpreadAssignment(parent)) return false
  if (ts.isForInStatement(parent) || ts.isForOfStatement(parent)) return parent.initializer === access
  return false
}

/** The names a const is only read through (a property read, or spread into an element): never written, aliased, called or passed. */
function onlyReadOrSpread(declaration: ts.VariableDeclaration, context: Context): boolean {
  return usesOf(declaration, context).every((use) => {
    const parent = use.parent
    if (ts.isJsxSpreadAttribute(parent) || ts.isSpreadAssignment(parent)) return true
    if ((ts.isPropertyAccessExpression(parent) || ts.isElementAccessExpression(parent)) && parent.expression === use) return !isWrite(parent) && !ts.isCallExpression(parent.parent)
    return false
  })
}

const isLiteral = (node: ts.Expression) => ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) || ts.isNumericLiteral(node) || node.kind === ts.SyntaxKind.TrueKeyword || node.kind === ts.SyntaxKind.FalseKeyword || node.kind === ts.SyntaxKind.NullKeyword

/** A token table: a module level const of literals, `as const` or frozen, with no spread, method, computed or `__proto__` key, never written or aliased. Returns its entries, or why not. */
function tableOf(declaration: ts.Node, context: Context): Map<string, ts.Expression> | string {
  if (!ts.isVariableDeclaration(declaration) || !declaration.initializer || !isConst(declaration) || !ts.isSourceFile(declaration.parent.parent.parent)) return 'a token table is a module level const'
  let value: ts.Expression = declaration.initializer
  const typed = ts.isAsExpression(value)
  value = unwrap(value)
  if (ts.isCallExpression(value) && ts.isPropertyAccessExpression(value.expression) && value.expression.name.text === 'freeze' && value.arguments.length === 1 && value.arguments[0]) {
    value = unwrap(value.arguments[0])
  } else if (!typed) {
    return 'a token table is declared `as const` (or Object.freeze)'
  }
  if (!ts.isObjectLiteralExpression(value)) return 'a token table is an object literal'
  const entries = new Map<string, ts.Expression>()
  for (const property of value.properties) {
    if (!ts.isPropertyAssignment(property)) return 'a token table has only key: literal entries (no spread, method, accessor or shorthand)'
    const key = nameOf(property.name)
    if (key === null || key === '__proto__') return 'a token table has literal keys, and never __proto__'
    const entry = unwrap(property.initializer)
    if (!isLiteral(entry)) return 'a token table holds only literals'
    entries.set(key, entry)
  }
  if (!usesOf(declaration, context).every((use) => {
    const parent = use.parent
    return (ts.isPropertyAccessExpression(parent) || ts.isElementAccessExpression(parent)) && parent.expression === use && !isWrite(parent) && !ts.isCallExpression(parent.parent)
  })) {
    return 'a token table is only read by key: never written to, aliased, spread or passed'
  }
  return entries
}

/** `url(#${id}-name)`: the words are an id's, the interpolations plain identifiers (a call or a property could return anything). */
function isReferenceTemplate(node: ts.Expression): boolean {
  if (!ts.isTemplateExpression(node)) return false
  const parts = [node.head.text, ...node.templateSpans.map((span) => span.literal.text)]
  return (
    /^url\(#[\w-]*$/.test(parts[0] ?? '') &&
    parts.slice(1, -1).every((part) => /^[\w-]*$/.test(part)) &&
    /^[\w-]*\)$/.test(parts.at(-1) ?? '') &&
    node.templateSpans.every((span) => ts.isIdentifier(unwrap(span.expression)))
  )
}

/** A helper declared in the file whose one result is a reference template: `const ref = (name: string) => \`url(#${uid}-${name})\``. */
function isReferenceHelper(callee: ts.Identifier, context: Context): boolean {
  const declaration = declarationOf(callee, context)
  if (!declaration || !ts.isVariableDeclaration(declaration) || !declaration.initializer || !isConst(declaration)) return false
  const fn = unwrap(declaration.initializer)
  if (!ts.isArrowFunction(fn) || ts.isBlock(fn.body)) return false
  return isReferenceTemplate(unwrap(fn.body))
}

/** Whether `expression` is an object that holds no paint and no style (a helper's or a constant's result), whatever else it carries. */
function paintFree(expression: ts.Expression, context: Context, depth = 0): boolean {
  if (depth > 6) return false
  const node = unwrap(expression)
  if (isNothing(node)) return true
  if (ts.isObjectLiteralExpression(node)) {
    return node.properties.every((property) => {
      if (ts.isSpreadAssignment(property)) return paintFree(property.expression, context, depth + 1)
      if (!ts.isPropertyAssignment(property) && !ts.isShorthandPropertyAssignment(property)) return false
      const name = nameOf(property.name)
      return name !== null && name !== '__proto__' && name !== 'style' && !isPaint(name)
    })
  }
  if (ts.isConditionalExpression(node)) return paintFree(node.whenTrue, context, depth + 1) && paintFree(node.whenFalse, context, depth + 1)
  if (ts.isBinaryExpression(node) && [ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(node.operatorToken.kind)) {
    return paintFree(node.right, context, depth + 1) && (node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken || paintFree(node.left, context, depth + 1))
  }
  if (ts.isIdentifier(node)) {
    const declaration = declarationOf(node, context)
    return !!declaration && ts.isVariableDeclaration(declaration) && !!declaration.initializer && isConst(declaration) && onlyReadOrSpread(declaration, context) && paintFree(declaration.initializer, context, depth + 1)
  }
  if (ts.isCallExpression(node) && ts.isIdentifier(unwrap(node.expression))) {
    const declaration = declarationOf(unwrap(node.expression) as ts.Identifier, context)
    const fn = declaration && ts.isFunctionDeclaration(declaration) ? declaration : declaration && ts.isVariableDeclaration(declaration) && declaration.initializer && isConst(declaration) ? unwrap(declaration.initializer) : null
    if (!fn || !(ts.isFunctionDeclaration(fn) || ts.isArrowFunction(fn) || ts.isFunctionExpression(fn)) || !fn.body) return false
    if (!ts.isBlock(fn.body)) return paintFree(fn.body, context, depth + 1)
    const returns: ts.Expression[] = []
    const visit = (child: ts.Node) => {
      if (ts.isFunctionLike(child) && child !== fn) return
      if (ts.isReturnStatement(child) && child.expression) returns.push(child.expression)
      ts.forEachChild(child, visit)
    }
    visit(fn.body)
    return returns.length > 0 && returns.every((value) => paintFree(value, context, depth + 1))
  }
  return false
}

/** The violations of one paint expression: empty when it is in an allowed form. */
function paintViolations(expression: ts.Expression, context: Context): string[] {
  const node = unwrap(expression)
  if (ts.isAsExpression(node) || ts.isSatisfiesExpression(node) || ts.isTypeAssertionExpression(node) || ts.isNonNullExpression(node)) {
    return [report(node, context, `a paint is not cast or asserted; write ${FORMS}`)]
  }
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return allowed(node.text) ? [] : [report(node, context, 'not an allowed paint: use none, currentColor, var(--token) with no fallback, or a url(#id) reference')]
  if (isNothing(node)) return []
  if (ts.isTemplateExpression(node)) return isReferenceTemplate(node) ? [] : [report(node, context, 'interpolation in a paint: build a reference only as url(#${id}-name) with plain identifiers')]
  if (ts.isConditionalExpression(node)) return [...paintViolations(node.whenTrue, context), ...paintViolations(node.whenFalse, context)]
  if (ts.isBinaryExpression(node)) {
    const operator = node.operatorToken.kind
    if (operator === ts.SyntaxKind.AmpersandAmpersandToken) return paintViolations(node.right, context)
    if (operator === ts.SyntaxKind.BarBarToken || operator === ts.SyntaxKind.QuestionQuestionToken) return [...paintViolations(node.left, context), ...paintViolations(node.right, context)]
    return [report(node, context, `an operator in a paint; write ${FORMS}`)]
  }
  if (ts.isCallExpression(node)) {
    const callee = unwrap(node.expression)
    return ts.isIdentifier(callee) && isReferenceHelper(callee, context) ? [] : [report(node, context, 'a call in a paint: only a ref() helper declared in this file as (name) => `url(#${id}-${name})` is allowed')]
  }
  if (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
    const table = unwrap(node.expression)
    if (!ts.isIdentifier(table)) return [report(node, context, 'a paint is read from a module level token table by a literal key')]
    const key = ts.isPropertyAccessExpression(node) ? node.name.text : literalKey(node.argumentExpression)
    if (key === null) return [report(node, context, 'a token table is read with a literal key')]
    const declaration = declarationOf(table, context)
    const entries = declaration ? tableOf(declaration, context) : 'the table is not declared in this file'
    if (typeof entries === 'string') return [report(node, context, entries)]
    const entry = entries.get(key)
    if (entry === undefined) return [report(node, context, `the token table has no ${key}`)]
    return ts.isStringLiteral(entry) || ts.isNoSubstitutionTemplateLiteral(entry) ? (allowed(entry.text) ? [] : [report(node, context, `the token ${key} is not an allowed paint`)]) : [report(node, context, `the token ${key} is not a string`)]
  }
  if (ts.isIdentifier(node)) {
    const declaration = declarationOf(node, context)
    // A component's own paint prop: what reaches it is checked where the component is drawn (every paint attribute is), and its default here.
    if (declaration && ts.isBindingElement(declaration) && isPaint(nameOf(declaration.propertyName ?? declaration.name) ?? '') && ts.isObjectBindingPattern(declaration.parent) && ts.isParameter(declaration.parent.parent)) {
      const parameter = declaration.parent.parent
      return [...(declaration.initializer ? paintViolations(declaration.initializer, context) : []), ...(parameter.initializer ? [report(parameter.initializer, context, 'a default on the whole parameter can set a paint: put the default on the prop, `{ stroke = "none" }`')] : [])]
    }
    return [report(node, context, `a paint is a literal, a token table read or a destructured paint prop, not a variable; write ${FORMS}`)]
  }
  return [report(node, context, `not an allowed form of paint; write ${FORMS}`)]
}

function literalKey(expression: ts.Expression): string | null {
  const node = unwrap(expression)
  return ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) || ts.isNumericLiteral(node) ? node.text : null
}

/** The violations of an object spread into an element, or a style object. */
function objectViolations(expression: ts.Expression, context: Context, style: boolean): string[] {
  const node = unwrap(expression)
  if (isNothing(node)) return []
  if (ts.isObjectLiteralExpression(node)) {
    return node.properties.flatMap((property) => {
      if (ts.isSpreadAssignment(property)) return objectViolations(property.expression, context, style)
      if (ts.isShorthandPropertyAssignment(property)) {
        const name = property.name.text
        if (name === '__proto__') return [report(property, context, '__proto__ is not a key here')]
        if (!style && name === 'style') return [report(property, context, 'a style passed by shorthand cannot be read: write style={{ ... }} in place')]
        return isPaint(name) ? paintViolations(property.name, context) : []
      }
      if (ts.isPropertyAssignment(property)) {
        const name = nameOf(property.name)
        if (name === null) return [report(property, context, 'a key computed at run time could be a paint: use a literal key')]
        if (name === '__proto__') return [report(property, context, '__proto__ is not a key here')]
        if (!style && name === 'style') return objectViolations(property.initializer, context, true)
        return isPaint(name) ? paintViolations(property.initializer, context) : []
      }
      return [report(property, context, 'a method or accessor in props: use plain key: value entries')]
    })
  }
  if (ts.isConditionalExpression(node)) return [...objectViolations(node.whenTrue, context, style), ...objectViolations(node.whenFalse, context, style)]
  if (ts.isBinaryExpression(node) && [ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(node.operatorToken.kind)) {
    return node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken
      ? objectViolations(node.right, context, style)
      : [...objectViolations(node.left, context, style), ...objectViolations(node.right, context, style)]
  }
  // Not written in place: only an object that carries no paint and no style at all can be spread.
  return paintFree(node, context) ? [] : [report(node, context, 'a spread is an object literal written in place, or one that holds no paint and no style (a constant or a helper\'s result, never written to)')]
}

/**
 * Every place in `text` (a .tsx module) where a paint is not in an allowed form: a paint
 * attribute on any element or component, a style object's paint, or an object spread into an
 * element that is not provably paint-free.
 */
export function literalPaintViolations(text: string, fileName = 'module.tsx'): string[] {
  const source = ts.createSourceFile(fileName, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const context: Context = { source }
  const found: string[] = []
  const visit = (node: ts.Node) => {
    if (ts.isJsxAttribute(node)) {
      const name = nameOf(node.name) ?? ''
      const value = node.initializer
      if (value && (isPaint(name) || name === 'style')) {
        if (ts.isStringLiteral(value)) {
          if (name === 'style' || !allowed(value.text)) found.push(report(node, context, name === 'style' ? 'a style is an object, written in place' : 'not an allowed paint: use none, currentColor, var(--token) with no fallback, or a url(#id) reference'))
        } else if (ts.isJsxExpression(value) && value.expression) {
          found.push(...(name === 'style' ? objectViolations(value.expression, context, true) : paintViolations(value.expression, context)))
        } else {
          found.push(report(node, context, 'a paint has a value'))
        }
      }
    } else if (ts.isJsxSpreadAttribute(node)) {
      found.push(...objectViolations(node.expression, context, false))
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
  return found
}
