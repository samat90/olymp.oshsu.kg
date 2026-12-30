/* Tests of the code hints of the Compiler section (resources/editor/compiler-hints.js): nothing is offered inside
 * a comment or a string, and in Rust a lifetime (&'a str) is not taken for the start of a string.
 *
 *     node scripts/dev/test_compiler_hints.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'editor', 'compiler-hints.js'), 'utf8');
const inCommentOrString = new Function(
    SOURCE.slice(SOURCE.indexOf('function inCommentOrString'), SOURCE.indexOf('var registered')) +
    'return inCommentOrString;')();

test('Rust: lifetimes and character literals do not open a string', () => {
    assert.strictEqual(inCommentOrString("fn f<'a>(x: &'a str) -> &'a str { x", 'rust'), false);
    assert.strictEqual(inCommentOrString("let c = '\\n'; v.", 'rust'), false);
    assert.strictEqual(inCommentOrString("let q = '\"'; v.", 'rust'), false);
    assert.strictEqual(inCommentOrString('let s = "it\'s"; v.', 'rust'), false);
});

test('Rust: strings and comments still hide the hints', () => {
    assert.strictEqual(inCommentOrString("let c = 'x'; let s = \"ab", 'rust'), true);
    assert.strictEqual(inCommentOrString('let x = 1; // pri', 'rust'), true);
});

test('Other languages keep their rules', () => {
    assert.strictEqual(inCommentOrString("s = 'ab", 'python'), true);
    assert.strictEqual(inCommentOrString('x = 1  # co', 'python'), true);
    assert.strictEqual(inCommentOrString("writeln('it''s", 'pascal'), true);
});
