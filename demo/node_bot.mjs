// Optional language-neutral demo. Run with Node.js 22+; no npm install.
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';

const fixtures = JSON.parse(readFileSync(new URL('./answers.json', import.meta.url), 'utf8'));
const port = Number(process.env.DEMO_PORT ?? 8766);
if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error('Invalid DEMO_PORT');
const server = createServer(async (req, res) => {
  const reply = (status, data) => {
    res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(data));
  };
  if (req.method !== 'POST' || req.url !== '/api/message') {
    reply(404, { error: 'Use POST /api/message.' });
    return;
  }
  const chunks = [];
  let size = 0;
  try {
    for await (const data of req) {
      size += data.length;
      if (size <= 16384) chunks.push(data);
    }
    if (size > 16384) {
      reply(413, { error: 'Request too large.' });
      return;
    }
    const value = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    if (typeof value?.input?.text !== 'string') throw new Error('Invalid input');
    const message = value.input.text;
    const text = Object.hasOwn(fixtures, message)
      ? fixtures[message].answer : "I don't have information about that.";
    reply(200, { output: [{ text }] });
  } catch {
    if (!res.destroyed) reply(400, { error: 'Pass input.text as a JSON string.' });
  }
});
server.listen(port, '127.0.0.1', () => {
  console.log('Listening on http://127.0.0.1:' + server.address().port + '/api/message');
});
