// UI contract test: delayed transport only; native execution is tested by each host.
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
const browser = await chromium.launch({executablePath: process.env.TEST_CHROMIUM || undefined, args: ['--no-sandbox']});
try {
  const page = await browser.newPage();
  await page.setContent('<main id="panel"></main>');
  await page.addScriptTag({path: 'argws_assistant/assets/operator.js'});
  await page.evaluate(() => {
    let messages = [];
    window.calls = [];
    window.panel = window.ARGWSOperator.mount(document.querySelector('#panel'), {
      request: async (path, options) => {
        window.calls.push([path, options.method]);
        await new Promise(resolve => setTimeout(resolve, 200));
        if (path === '/catalog') return {context: {}, operations: [{id: 'test.list', title: 'Consulta de ensaio', mode: 'read', input_schema: {type: 'object', properties: {}}}]};
        if (path === '/conversation') return {conversation: {id: 'private', revision: 1}, messages, attachments: [], operations: [], notifications: []};
        if (path === '/monitors') return {items: []};
        if (path === '/messages') { messages = [{role: 'user', text: options.body.text}]; return {}; }
        throw Error('Unexpected transport call');
      },
    });
  });
  const send = page.getByRole('button', {name: 'Enviar', exact: true});
  assert.equal(await send.isDisabled(), true);
  // The catalog appears before the initial conversation and monitors have loaded.
  await page.getByRole('heading', {name: 'Consulta de ensaio'}).waitFor();
  assert.equal(await page.getByRole('button', {name: 'Consultar / gerar'}).isDisabled(), true);
  await page.getByLabel('Mensagem para o assistente').fill('Pedido preservado');
  await send.click();
  await page.locator('.argws-message').getByText('Pedido preservado', {exact: true}).waitFor();
  const posts = await page.evaluate(() => window.calls.filter(([path, method]) => path === '/messages' && method === 'POST').length);
  assert.equal(posts, 1);
  await page.evaluate(() => window.panel.destroy());
  console.log('Embedded UI: initial loading disables late-rendered controls; first message is delivered exactly once.');
} finally { await browser.close(); }
