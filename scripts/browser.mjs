import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const browser = await chromium.launch({
  executablePath: process.env.TEST_CHROMIUM || undefined,
  args: ['--no-sandbox'],
});
try {
  for (const viewport of [{width: 1280, height: 800}, {width: 390, height: 844}]) {
    const page = await browser.newPage({viewport});
    await page.goto('http://127.0.0.1:48160/panel');
    await page.getByLabel('Token de demonstração').fill('a'.repeat(64));
    await page.getByRole('button', {name:'Conectar', exact:true}).click();
    await page.getByText('Conectado.', {exact:true}).waitFor();
    await page.getByRole('button', {name:'Consultar resumo'}).click();
    await page.locator('#data').getByText(/"pending": 3/).waitFor();
    await page.getByLabel('Aplicação', {exact:true}).selectOption('pige');
    assert.equal(await page.locator('#avatar').textContent(), '●');
    await page.getByLabel("Pergunte sobre a aplicação").fill("Onde vejo matrículas?");
    await page.getByRole("button", {name:"Perguntar"}).click();
    await page.locator("#data").getByText(/pig-001/).waitFor();
    await page.getByRole('button', {name:'Preparar revisão'}).click();
    await page.getByRole('heading', {name:'Prévia de revisão'}).waitFor();
    await page.getByLabel('Token de outro revisor').fill('b'.repeat(64));
    await page.getByRole('button', {name:'Confirmar revisão'}).click();
    await page.getByText('Revisão local confirmada.', {exact:true}).waitFor();
    await page.getByRole('button', {name:'Sair'}).click();
    assert.equal(await page.locator('#preview').isVisible(), false);
    assert.equal(await page.locator('#data').textContent(), '');
    assert.equal(await page.evaluate(() => localStorage.length + sessionStorage.length), 0);
    await page.close();
  }
} finally { await browser.close(); }
