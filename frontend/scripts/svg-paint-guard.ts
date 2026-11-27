// Reads a component's JSX with the TypeScript compiler, so a literal colour reaching an SVG paint
// cannot hide behind the way it is written: a quoted attribute, an expression, a template, a
// conditional, a helper, a spread, a style object. The badge art takes every colour from the
// stylesheet, where the paint guard reads it (css-guards.ts, badgePaintViolations); this checks
// that the drawing's source holds none of its own (docs/design-rules.md, B4). What it can resolve
// in the file it follows (constants, constant tables and spreads, helpers, a component's
// destructured defaults); what it cannot (an import, an unknown call, a key computed at run
// time, a method) it reports: it fails closed. It reads source, not the rendered page.
import ts from 'typescript'

/** The attributes (and style properties) that paint, compared without case or dashes: `stop-color` is `stopcolor`. */
const PAINTS = new Set(['fill', 'stroke', 'stopcolor', 'floodcolor', 'lightingcolor', 'color'])
const isPaint = (name: string) => PAINTS.has(name.replace(/-/g, '').toLowerCase())

/** What a paint may be in the drawing: nothing of its own (none, the inherited colour) or a reference to a gradient or a filter it defines. */
const ALLOWED = /^(?:none|currentColor|url\(#[\w-]+\))$/

/** The file read, and the expressions already followed (per kind of reading), so a helper is read once and a cycle ends. */
type Context = { source: ts.SourceFile; seen: Set<ts.Node>; seenObjects: Set<ts.Node> }

function nameOf(name: ts.PropertyName | ts.JsxAttributeName | ts.BindingName): string | null {
  if (ts.isIdentifier(name) || ts.isStringLiteral(name) || ts.isNoSubstitutionTemplateLiteral(name) || ts.isNumericLiteral(name)) return name.text
  // A computed key that is a literal (`['fill']`) names its property as plainly as a bare one does; any other computed key is not readable here.
  if (ts.isComputedPropertyName(name)) return literalKey(name.expression)
  if (ts.isJsxNamespacedName(name)) return `${name.namespace.text}:${name.name.text}`
  return null
}

/** A key written as a literal: a string, a template with no parts, or a number. Anything else is not known until run time. */
function literalKey(expression: ts.Expression): string | null {
  const node = unwrap(expression)
  return ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) || ts.isNumericLiteral(node) ? node.text : null
}

const where = (node: ts.Node, context: Context) => {
  const { line } = context.source.getLineAndCharacterOfPosition(node.getStart(context.source))
  return `${context.source.fileName}:${String(line + 1)} ${node.getText(context.source)}`
}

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

/** Every expression a function can return. */
function returnsOf(fn: ts.FunctionLikeDeclaration): ts.Expression[] {
  if (!fn.body) return []
  if (!ts.isBlock(fn.body)) return [fn.body]
  const found: ts.Expression[] = []
  const visit = (node: ts.Node) => {
    if (ts.isFunctionLike(node) && node !== fn) return
    if (ts.isReturnStatement(node) && node.expression) found.push(node.expression)
    ts.forEachChild(node, visit)
  }
  visit(fn.body)
  return found
}

const unwrap = (expression: ts.Expression): ts.Expression =>
  ts.isParenthesizedExpression(expression) || ts.isAsExpression(expression) || ts.isSatisfiesExpression(expression) || ts.isNonNullExpression(expression) || ts.isTypeAssertionExpression(expression)
    ? unwrap(expression.expression)
    : expression

/**
 * Whatever can reach a paint from `expression`, checked: a string must be allowed, every branch
 * of a conditional or a fallback is followed, a helper's returns and a constant's value are read.
 * Anything it cannot follow is a violation: it fails closed.
 */
function paintViolations(expression: ts.Expression, context: Context): string[] {
  const node = unwrap(expression)
  if (context.seen.has(node)) return []
  context.seen.add(node)
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return ALLOWED.test(node.text) ? [] : [where(node, context)]
  if (ts.isTemplateExpression(node)) {
    // A reference built from its parts: `url(#${uid}-${name})`, its words only an id's.
    const parts = [node.head.text, ...node.templateSpans.map((span) => span.literal.text)]
    const reference = /^url\(#[\w-]*$/.test(parts[0] ?? '') && parts.slice(1, -1).every((part) => /^[\w-]*$/.test(part)) && /^[\w-]*\)$/.test(parts.at(-1) ?? '')
    return reference ? [] : [where(node, context)]
  }
  if (node.kind === ts.SyntaxKind.UndefinedKeyword || node.kind === ts.SyntaxKind.NullKeyword) return []
  if (ts.isIdentifier(node) && node.text === 'undefined') return []
  if (ts.isConditionalExpression(node)) return [...paintViolations(node.whenTrue, context), ...paintViolations(node.whenFalse, context)]
  if (ts.isBinaryExpression(node)) {
    const operator = node.operatorToken.kind
    if (operator === ts.SyntaxKind.AmpersandAmpersandToken) return paintViolations(node.right, context)
    if (operator === ts.SyntaxKind.BarBarToken || operator === ts.SyntaxKind.QuestionQuestionToken) return [...paintViolations(node.left, context), ...paintViolations(node.right, context)]
    return [where(node, context)]
  }
  if (ts.isCallExpression(node)) {
    const callee = unwrap(node.expression)
    const fn = ts.isIdentifier(callee) ? functionOf(callee, context) : null
    return fn ? returnsOf(fn).flatMap((value) => paintViolations(value, context)) : [where(node, context)]
  }
  if (ts.isIdentifier(node)) {
    const declaration = declarationOf(node, context)
    if (declaration && ts.isVariableDeclaration(declaration) && declaration.initializer && isConstant(declaration)) return paintViolations(declaration.initializer, context)
    // A component's own paint prop: what reaches it is checked where the component is drawn (every paint attribute is).
    // Its default is the paint when nothing is passed, so the default is held to the same rule here.
    if (declaration && ts.isBindingElement(declaration) && isPaint(nameOf(declaration.propertyName ?? declaration.name) ?? '') && ts.isParameter(declaration.parent.parent)) {
      return declaration.initializer ? paintViolations(declaration.initializer, context) : []
    }
    return [where(node, context)]
  }
  if (ts.isElementAccessExpression(node) || ts.isPropertyAccessExpression(node)) {
    // A value read from a table: the entry its key names (every entry when the key is not a literal), when the table is a constant in this file.
    const values = valuesRead(node, context)
    return values ? values.flatMap((value) => paintViolations(value, context)) : [where(node, context)]
  }
  return [where(node, context)]
}

const isConstant = (declaration: ts.VariableDeclaration) => ts.isVariableDeclarationList(declaration.parent) && (declaration.parent.flags & ts.NodeFlags.Const) !== 0

function functionOf(callee: ts.Identifier, context: Context): ts.FunctionLikeDeclaration | null {
  const declaration = declarationOf(callee, context)
  if (!declaration) return null
  if (ts.isFunctionDeclaration(declaration)) return declaration
  if (ts.isVariableDeclaration(declaration) && declaration.initializer && isConstant(declaration)) {
    const value = unwrap(declaration.initializer)
    if (ts.isArrowFunction(value) || ts.isFunctionExpression(value)) return value
  }
  return null
}

/** The key a property or element access names, or null (every entry) when it is not a literal. */
function keyRead(node: ts.ElementAccessExpression | ts.PropertyAccessExpression): string | null {
  return ts.isPropertyAccessExpression(node) ? node.name.text : literalKey(node.argumentExpression)
}

/**
 * The expressions a table access can read, or null when it cannot be known here (fail closed):
 * the entry the key names when it is a literal, every entry when it is not. The table is a
 * constant object or array in this file, or one reached through other such reads and spreads.
 */
function valuesRead(node: ts.ElementAccessExpression | ts.PropertyAccessExpression, context: Context, depth = 0): ts.Expression[] | null {
  if (depth > 8) return null
  const tables = valuesOf(node.expression, context, depth + 1)
  if (!tables) return null
  const key = keyRead(node)
  const found: ts.Expression[] = []
  for (const table of tables) {
    const entries = entriesOf(table, key, context, depth + 1)
    if (!entries) return null
    found.push(...entries)
  }
  return found
}

/** The lists joined, or null when any of them could not be read (fail closed). */
function allOf(lists: (ts.Expression[] | null)[]): ts.Expression[] | null {
  const joined: ts.Expression[] = []
  for (const list of lists) {
    if (!list) return null
    joined.push(...list)
  }
  return joined
}

/** What an expression can be, when it is a table or a read from one: constants are followed to their value, a conditional to both branches. */
function valuesOf(expression: ts.Expression, context: Context, depth: number): ts.Expression[] | null {
  if (depth > 8) return null
  const node = unwrap(expression)
  if (ts.isObjectLiteralExpression(node) || ts.isArrayLiteralExpression(node)) return [node]
  if (ts.isConditionalExpression(node)) {
    return allOf([valuesOf(node.whenTrue, context, depth + 1), valuesOf(node.whenFalse, context, depth + 1)])
  }
  if (ts.isIdentifier(node)) {
    const declaration = declarationOf(node, context)
    return declaration && ts.isVariableDeclaration(declaration) && declaration.initializer && isConstant(declaration) ? valuesOf(declaration.initializer, context, depth + 1) : null
  }
  if (ts.isElementAccessExpression(node) || ts.isPropertyAccessExpression(node)) {
    const read = valuesRead(node, context, depth + 1)
    if (!read) return null
    return allOf(read.map((value) => valuesOf(value, context, depth + 1)))
  }
  return null
}

/** The entries of one table literal under `key` (all of them when `key` is null); a spread is read through, and what cannot be read is null. */
function entriesOf(table: ts.Expression, key: string | null, context: Context, depth: number): ts.Expression[] | null {
  if (depth > 8) return null
  if (ts.isArrayLiteralExpression(table)) {
    const found: ts.Expression[] = []
    let index = 0
    let known = true
    for (const element of table.elements) {
      if (ts.isOmittedExpression(element)) {
        index++
        continue
      }
      if (ts.isSpreadElement(element)) {
        const spread = valuesOf(element.expression, context, depth + 1)
        if (!spread) return null
        for (const inner of spread) {
          const entries = entriesOf(inner, null, context, depth + 1)
          if (!entries) return null
          found.push(...entries)
        }
        known = false // positions after a spread are not known
        continue
      }
      if (key === null || !known || key === String(index)) found.push(element)
      index++
    }
    return found
  }
  if (!ts.isObjectLiteralExpression(table)) return null
  const found: ts.Expression[] = []
  for (const property of table.properties) {
    if (ts.isSpreadAssignment(property)) {
      const spread = valuesOf(property.expression, context, depth + 1)
      if (!spread) return null
      for (const inner of spread) {
        const entries = entriesOf(inner, key, context, depth + 1)
        if (!entries) return null
        found.push(...entries)
      }
      continue
    }
    const name = ts.isShorthandPropertyAssignment(property) || ts.isPropertyAssignment(property) ? nameOf(property.name) : null
    // A method, an accessor or a key computed at run time could be anything: unreadable.
    if (name === null) return null
    if (key !== null && name !== key) continue
    found.push(ts.isShorthandPropertyAssignment(property) ? property.name : (property as ts.PropertyAssignment).initializer)
  }
  return found
}

/** The paints an object spread into an element (or a style) can carry: its paint properties, checked, and anything it cannot read, a violation. */
function objectViolations(expression: ts.Expression, context: Context, { style = false }: { style?: boolean } = {}): string[] {
  const node = unwrap(expression)
  if (context.seenObjects.has(node)) return []
  context.seenObjects.add(node)
  if (ts.isObjectLiteralExpression(node)) {
    return node.properties.flatMap((property) => {
      if (ts.isSpreadAssignment(property)) return objectViolations(property.expression, context, { style })
      if (ts.isShorthandPropertyAssignment(property)) {
        if (!style && property.name.text === 'style') return objectViolations(property.name, context, { style: true })
        return isPaint(property.name.text) ? paintViolations(property.name, context) : []
      }
      if (ts.isPropertyAssignment(property)) {
        const name = nameOf(property.name)
        if (name === null) return [where(property, context)]
        if (!style && name === 'style') return objectViolations(property.initializer, context, { style: true })
        return isPaint(name) ? paintViolations(property.initializer, context) : []
      }
      return [where(property, context)]
    })
  }
  if (node.kind === ts.SyntaxKind.UndefinedKeyword || node.kind === ts.SyntaxKind.NullKeyword || (ts.isIdentifier(node) && node.text === 'undefined')) return []
  if (ts.isConditionalExpression(node)) return [...objectViolations(node.whenTrue, context, { style }), ...objectViolations(node.whenFalse, context, { style })]
  if (ts.isBinaryExpression(node) && [ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(node.operatorToken.kind)) {
    return node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken ? objectViolations(node.right, context, { style }) : [...objectViolations(node.left, context, { style }), ...objectViolations(node.right, context, { style })]
  }
  if (ts.isCallExpression(node)) {
    const callee = unwrap(node.expression)
    const fn = ts.isIdentifier(callee) ? functionOf(callee, context) : null
    return fn ? returnsOf(fn).flatMap((value) => objectViolations(value, context, { style })) : [where(node, context)]
  }
  if (ts.isIdentifier(node)) {
    const declaration = declarationOf(node, context)
    if (declaration && ts.isVariableDeclaration(declaration) && declaration.initializer && isConstant(declaration)) return objectViolations(declaration.initializer, context, { style })
    return [where(node, context)]
  }
  if (ts.isElementAccessExpression(node) || ts.isPropertyAccessExpression(node)) {
    // An object read from a table: every object it can be is read, an unknown key reads them all.
    const values = valuesRead(node, context)
    return values ? values.flatMap((value) => objectViolations(value, context, { style })) : [where(node, context)]
  }
  return [where(node, context)]
}

/**
 * Every place in `text` (a .tsx module) where a colour of the module's own could reach an SVG
 * paint: a paint attribute, on any element or component, written any way; a style object's
 * paint; or an object spread into an element that carries one (or that cannot be read here).
 */
export function literalPaintViolations(text: string, fileName = 'module.tsx'): string[] {
  const source = ts.createSourceFile(fileName, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const context: Context = { source, seen: new Set(), seenObjects: new Set() }
  const found: string[] = []
  const visit = (node: ts.Node) => {
    if (ts.isJsxAttribute(node)) {
      const name = nameOf(node.name) ?? ''
      const value = node.initializer
      if (value && (isPaint(name) || name === 'style')) {
        if (ts.isStringLiteral(value)) {
          if (name === 'style' || !ALLOWED.test(value.text)) found.push(where(node, context))
        } else if (ts.isJsxExpression(value) && value.expression) {
          found.push(...(name === 'style' ? objectViolations(value.expression, context, { style: true }) : paintViolations(value.expression, context)))
        } else {
          found.push(where(node, context))
        }
      }
    } else if (ts.isJsxSpreadAttribute(node)) {
      found.push(...objectViolations(node.expression, context))
    }
    ts.forEachChild(node, visit)
  }
  visit(source)
  return found
}
