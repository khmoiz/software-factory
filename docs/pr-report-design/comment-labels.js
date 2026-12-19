const labels = { B: 'Blocker', F: 'Follow-up', X: 'Not checked' };

function expandCommentLabels(body) {
  let fence;
  return body.split('\n').map(line => {
    const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    if (fence) {
      if (marker && marker[1][0] === fence[0] &&
          marker[1].length >= fence.length && !marker[2].trim()) {
        fence = undefined;
      }
      return line;
    }
    if (marker) {
      fence = marker[1];
      return line;
    }
    return line.replace(/^([BFX])(\d*):/, (_, label, number) =>
      labels[label] + (number ? ' ' + number : '') + ':');
  }).join('\n');
}

if (typeof module !== "undefined") module.exports = { expandCommentLabels };
