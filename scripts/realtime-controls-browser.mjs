// Controlled browser transport; no real microphone, customer files or paid API.
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
const browser=await chromium.launch({headless:true,args:['--no-sandbox','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']});
try{
 for(const width of [1440,390]){
  const page=await browser.newPage({viewport:{width,height:1000},permissions:['microphone']});const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('https://assistant.test/**',r=>r.fulfill({contentType:'text/html',body:'<meta charset="utf-8"><div id="panel"></div>'}));await page.goto('https://assistant.test');
  await page.addStyleTag({path:'argws_assistant/assets/operator.css'});await page.addScriptTag({path:'argws_assistant/assets/operator.js'});
  await page.evaluate(()=>{
   const copy=v=>structuredClone(v);let messages=[],turn=null,notes=[],files=[];window.posts=0;window.transcriptions=0;window.stale=true;window.transcriptionDelay=350;
   window.panel=window.ARGWSOperator.mount(document.querySelector('#panel'),{docked:true,close:()=>window.panel.destroy(),request:async(path,o)=>{
    if(path==='/catalog')return{chat:{mode:'durable'},ai:{enabled:true,configured:true,allow_data:true,voice_enabled:true,model:'selected-model'},operations:[]};
    if(path==='/conversation'){const data=copy({conversation:{id:'private',revision:1},messages:window.stale?[]:messages,turns:turn?[turn]:[],operations:[],attachments:files,notifications:notes});return window.holdRefresh?await new Promise(resolve=>{window.releaseRefresh=()=>resolve(data);}):data;}
    if(path==='/turns'){window.posts++;window.key=o.body.client_key;return await new Promise(resolve=>{window.accept=()=>{turn={id:'one',revision:1,status:'running',created_at:Date.now()/1000,partial_text:'Resposta em andamento',operations:[]};messages=[{id:'u1',revision:1,role:'user',text:o.body.text,client_key:o.body.client_key}];resolve(copy(turn));};});}
    if(path.startsWith('/turns/')){await new Promise(r=>setTimeout(r,300));return copy(turn);}
    if(path==='/attachments'){o.onUploadProgress({loaded:512,total:2048});return await new Promise(resolve=>{window.finishUpload=()=>{window.holdRefresh=true;o.onUploadProgress({loaded:2048,total:2048});files=[{id:'file-1',name:'documento.pdf',size:2048}];resolve({items:files});};});}
    if(path==='/transcriptions'){window.transcriptions++;if(o.body.get('confirmed')!=='true')throw Error('Missing recording consent');await new Promise((resolve,reject)=>{const timer=setTimeout(resolve,window.transcriptionDelay);o.signal.addEventListener('abort',()=>{clearTimeout(timer);reject(new DOMException('Cancelado','AbortError'));},{once:true});});return{text:'Texto transcrito para revisão.'};}
    throw Error('Unexpected '+path);
   }});
   window.changeSnapshot=()=>notes=[{id:'notice',revision:1,status:'open',title:'Atualização recebida',recommendation:'Estado novo com histórico antigo'}];
   window.finish=()=>{window.stale=false;turn={...turn,revision:2,status:'completed',partial_text:''};messages.unshift({id:'a1',revision:1,role:'assistant',text:'Resposta concluída com a janela aberta.'});};
  });
  const input=page.getByLabel('Mensagem para o assistente'),send=page.getByRole('button',{name:'Enviar',exact:true});await page.getByRole('heading',{name:'Como posso ajudar?'}).waitFor();
  await input.fill('Mensagem que precisa continuar visível');await send.click();await page.getByText('Mensagem que precisa continuar visível',{exact:true}).waitFor();
  await page.evaluate(()=>window.changeSnapshot());await page.getByText('Atualização recebida',{exact:true}).waitFor();assert.equal(await page.getByText('Mensagem que precisa continuar visível',{exact:true}).count(),1);
  await page.evaluate(()=>window.accept());await page.getByText('Resposta em andamento',{exact:true}).waitFor();await page.waitForTimeout(1200);assert.equal(await page.getByText('Mensagem que precisa continuar visível',{exact:true}).count(),1);assert.equal(await page.evaluate(()=>window.posts),1);
  await page.evaluate(()=>window.finish());await page.getByText('Resposta concluída com a janela aberta.',{exact:true}).waitFor();await page.waitForFunction(()=>!document.querySelector('[aria-label="Enviar"]').disabled);assert.equal(await page.getByText('Mensagem que precisa continuar visível',{exact:true}).count(),1);assert.equal(await page.locator('.argws-pending').count(),0);
  await page.getByLabel('Anexos em lote').setInputFiles({name:'documento.pdf',mimeType:'application/pdf',buffer:Buffer.alloc(2048,65)});const bar=page.getByRole('progressbar',{name:'Progresso do envio de arquivos'});await bar.waitFor();assert.equal(await bar.evaluate(e=>e.value),25);
  await page.evaluate(()=>window.finishUpload());await page.getByText('documento.pdf · 2 KB',{exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'Analisar seleção',exact:true}).isDisabled(),true);await page.waitForFunction(()=>typeof window.releaseRefresh==='function');await page.evaluate(()=>{window.holdRefresh=false;window.releaseRefresh();});await page.waitForFunction(()=>!document.querySelector('[aria-label="Enviar"]').disabled);
  await input.fill('Texto que já estava digitado.');await page.getByRole('button',{name:'Gravar mensagem de voz',exact:true}).click();await page.getByText('Gravando',{exact:true}).waitFor();await page.waitForFunction(()=>document.querySelector('.argws-record-status time')?.textContent==='00:01');assert.match(await page.locator('.argws-record-status time').innerText(),/^00:0[1-9]$/);
  await page.getByRole('button',{name:'Concluir gravação',exact:true}).click();await page.getByText('Transcrevendo…',{exact:true}).waitFor();await page.getByText('Pronto para enviar · revise o texto abaixo',{exact:true}).waitFor();assert.equal(await input.inputValue(),'Texto que já estava digitado.\nTexto transcrito para revisão.');assert.equal(await page.evaluate(()=>window.transcriptions),1);assert.equal(await page.evaluate(()=>window.posts),1);
  await page.getByRole('button',{name:'Gravar mensagem de voz',exact:true}).click();await page.getByText('Gravando',{exact:true}).waitFor();await page.getByRole('button',{name:'Descartar gravação',exact:true}).click();await page.waitForTimeout(150);assert.equal(await page.evaluate(()=>window.transcriptions),1);assert.equal(await page.getByRole('button',{name:'Gravar mensagem de voz',exact:true}).isEnabled(),true);
  await page.evaluate(()=>window.transcriptionDelay=2000);await page.getByRole('button',{name:'Gravar mensagem de voz',exact:true}).click();await page.getByText('Gravando',{exact:true}).waitFor();await page.waitForTimeout(300);await page.getByRole('button',{name:'Concluir gravação',exact:true}).click();await page.getByText('Transcrevendo…',{exact:true}).waitFor();await page.getByRole('button',{name:'Descartar gravação',exact:true}).click();await page.waitForFunction(()=>!document.querySelector('[aria-label="Enviar"]').disabled);assert.equal(await input.inputValue(),'Texto que já estava digitado.\nTexto transcrito para revisão.');
  await page.screenshot({path:`dist/ui/realtime-controls-${width}.png`,fullPage:true});await input.press('Escape');assert.equal(await page.locator('.argws-operator').count(),0);assert.deepEqual(errors,[]);await page.close();
 }
 console.log('Realtime controls desktop/mobile: stale refresh, immediate message, no duplicate posts, upload bytes, timed recording, automatic transcription, draft preservation and cancellation passed.');
}finally{await browser.close();}
