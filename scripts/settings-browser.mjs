import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
await mkdir('dist/ui',{recursive:true});
const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
try{
 for(const width of [1440,390]){
  const page=await browser.newPage({viewport:{width,height:1000}});
  await page.route('https://assistant.test/**',r=>r.fulfill({body:'<meta charset="utf-8"><main id="settings"></main>',contentType:'text/html'}));
  await page.goto('https://assistant.test/');await page.addStyleTag({path:'argws_assistant/assets/operator.css'});await page.addScriptTag({path:'argws_assistant/assets/settings.js'});
  await page.evaluate(()=>{
   window.saved={revision:2,enabled:true,model:'previous-model',transcription_model:'previous-audio',has_key:true,max_output_tokens:4096,allow_data:false,voice_enabled:false};window.writes=[];window.catalogCalls=[];window.catalogFails=false;window.catalogDelay=0;
   window.view=window.ARGWSSettings.mount(document.querySelector('#settings'),{
    request:async options=>{if(options.method==='PUT'){window.writes.push(options.body);window.saved={...window.saved,...options.body,revision:window.saved.revision+1,has_key:true};delete window.saved.api_key;}return structuredClone(window.saved);},
    models:async options=>{window.catalogCalls.push(options.body);await new Promise(r=>setTimeout(r,window.catalogDelay));if(window.catalogFails)throw Error('Não foi possível consultar os modelos.');return{revision:2,items:['audio-only','embedding-only','future-model','ft:custom-model'].map(id=>({id}))};}
   });
  });
  await page.getByText('4 modelos disponíveis.',{exact:false}).waitFor();
  const select=page.getByLabel('Modelo do agente',{exact:true});
  assert.equal(await select.inputValue(),'previous-model');assert.equal(await select.locator('option').count(),6);
  assert.equal(await page.getByLabel('Chave da API',{exact:true}).inputValue(),'');
  assert(!/openai/i.test(await page.locator('body').innerText()));
  await page.getByLabel('Buscar modelo',{exact:true}).fill('custom');
  assert.equal(await select.inputValue(),'previous-model');await select.selectOption('ft:custom-model');
  await page.getByLabel('Buscar modelo',{exact:true}).fill('');
  assert.equal(await select.inputValue(),'ft:custom-model');
  await page.evaluate(()=>window.catalogFails=true);await page.getByRole('button',{name:'Atualizar lista de modelos',exact:true}).click();
  await page.getByText('Não foi possível consultar os modelos.',{exact:true}).waitFor();assert.equal(await select.inputValue(),'ft:custom-model');
  await page.getByRole('button',{name:'Salvar configurações',exact:true}).click();
  await page.getByText('Configuração salva.',{exact:false}).waitFor();
  const writes=await page.evaluate(()=>window.writes);assert.equal(writes.length,1);assert.equal(writes[0].model,'ft:custom-model');assert(!Object.hasOwn(writes[0],'provider'));
  assert.equal(await page.getByLabel('Chave da API',{exact:true}).inputValue(),'');
  await page.screenshot({path:`dist/ui/settings-${width}.png`,fullPage:true});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  // A late catalog from a superseded credential cannot repopulate the selection.
  await page.evaluate(()=>{window.catalogFails=false;window.catalogDelay=300;});
  await page.getByLabel('Chave da API',{exact:true}).fill('new-unsaved-secret');
  await page.getByRole('button',{name:'Atualizar lista de modelos',exact:true}).click();
  assert.equal(await page.getByRole('button',{name:'Salvar configurações',exact:true}).isDisabled(),true);
  await page.getByLabel('Chave da API',{exact:true}).fill('different-unsaved-secret');await page.waitForTimeout(350);
  assert.equal(await select.locator('option').count(),2);assert.equal(await select.inputValue(),'ft:custom-model');
  assert.equal(await page.evaluate(()=>window.writes.length),1);
  await page.evaluate(()=>window.view.destroy());assert.equal(await page.locator('.argws-settings').count(),0);
  await page.close();
 }
 console.log('Settings desktop/mobile: dynamic complete catalog, filter, exact selection, retained unavailable model, failures, key race and neutral labels passed.');
}finally{await browser.close();}
