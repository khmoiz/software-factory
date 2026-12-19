import assert from 'node:assert/strict';
import { test } from 'node:test';
import { expandCommentLabels } from './comment-labels.js';

test('expands line-leading labels outside code and preserves line positions', () => {
  const input = 'B: first\r\nF2: second\nX: third\nB1: fourth\nText B: inline\n`X: inline`\n    F: code\n````js\nB: code\n```\nF: code\n````\n~~~\nX: code\n~~~\nX3: last';
  const expected = input.replace('B: first', 'Blocker: first')
    .replace('F2: second', 'Follow-up 2: second')
    .replace('X: third', 'Not checked: third')
    .replace('B1: fourth', 'Blocker 1: fourth')
    .replace('X3: last', 'Not checked 3: last');
  assert.equal(expandCommentLabels(input), expected);
});
