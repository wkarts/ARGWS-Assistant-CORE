// Transport fixtures validate the shared UI, not native business execution.
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {mkdir} from 'node:fs/promises';
const browser=await chromium.launch({executablePath:process.env.TEST_CHROMIUM||undefined,args:['--no-sandbox']});
try{
 await mkdir('dist/ui',{recursive:true});
 for(const width of [1440,390]){
  const page=await browser.newPage({viewport:{width,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('https://assistant.test/**',r=>r.fulfill({body:'<meta charset="utf-8"><style>body{margin:0;background:#eaf0f2;font:16px system-ui}main{padding:40px;color:#526772}h1{font-size:24px}</style><main><h1>Aplicação · homologação</h1><p>Interface compartilhada do Assistant Core</p></main><div id="panel"></div>',contentType:'text/html'}));
  await page.goto('https://assistant.test/');await page.addStyleTag({path:'argws_assistant/assets/operator.css'});await page.addScriptTag({path:'argws_assistant/assets/operator.js'});
  await page.evaluate(()=>{
   let messages=[],turn=null;window.posts=0;window.failNext=false;window.failedReads=0;
   const copy=v=>structuredClone(v);window.finish=()=>{turn={...turn,status:'completed',revision:turn.revision+1,partial_text:''};messages.unshift({id:'a'+turn.id,revision:1,role:'assistant',text:'**Prévia disponível para conferência.**\n\n- Destino: unidade de homologação\n- Período solicitado: novembro de 2026\n\nConfira a proposta antes de aprovar a gravação.\n\nConteúdo literal: <img src=x onerror=alert(1)>'});};
   window.openPanel=()=>{window.panel=window.ARGWSOperator.mount(document.querySelector('#panel'),{docked:true,contextLabel:'Unidade de homologação · competência livre',close:()=>window.panel.destroy(),request:async(path,o)=>{
    await new Promise(r=>setTimeout(r,40));if(o.signal.aborted)throw new DOMException('Fechado','AbortError');
    if(path==='/catalog')return{preference_key:'fixture-user',chat:{mode:'durable'},ai:{enabled:true,configured:true,allow_data:true,model:'modelo de ensaio'},operations:[]};
    if(path==='/conversation')return copy({conversation:{id:'conversation',revision:1},messages,turns:turn?[turn]:[],attachments:[],operations:[],notifications:[]});
    if(path==='/turns'&&o.method==='POST'){window.posts++;turn={id:String(window.posts),revision:1,status:'running',partial_text:'Estou verificando o período solicitado…',label:'Consultando os dados autorizados',operations:[]};messages.unshift({id:'u'+turn.id,role:'user',revision:1,text:o.body.text,client_key:o.body.client_key});return copy(turn);}
    if(path.endsWith('/cancel')){turn={...turn,status:'cancelled',revision:turn.revision+1,error:{detail:'Resposta interrompida.'}};return copy(turn);}
    if(path.startsWith('/turns/')){if(window.failNext){window.failNext=false;window.failedReads++;throw Error('Connection dropped');}return copy(turn);}
    throw Error('Unexpected '+path);
   }});};window.openPanel();
  });
  const input=page.getByLabel('Mensagem para o assistente'),send=page.getByRole('button',{name:'Enviar',exact:true});await page.getByRole('heading',{name:'Como posso ajudar?'}).waitFor();
  if(width>600){
   const root=page.getByLabel('Conversa com o assistente'),move=page.getByLabel('Mover conversa');let box=await root.boundingBox(),handle=await move.boundingBox();
   await page.mouse.move(handle.x+8,handle.y+12);await page.mouse.down();await page.mouse.move(handle.x-220,handle.y+35,{steps:8});await page.mouse.up();const moved=await root.boundingBox();assert(moved.x<box.x-150);
   await page.getByLabel('Redimensionar conversa').press('Alt+ArrowLeft');const resized=await root.boundingBox();assert(resized.width<moved.width);
   await page.getByLabel('Expandir conversa').click();assert((await root.boundingBox()).width>width-30);await page.getByLabel('Restaurar tamanho da conversa').click();assert((await root.boundingBox()).width===resized.width);
  }
  for(let i=1;i<=3;i++){
   await input.fill('Confira os documentos do período solicitado. Pedido '+i);await input.press('Enter');
   await page.getByText('Estou verificando o período solicitado…',{exact:true}).waitFor();assert.equal(await send.isDisabled(),true);assert.equal(await input.isEditable(),true);
   await input.fill('Rascunho da próxima mensagem');
   if(i===1){await page.getByRole('button',{name:'Fechar assistente'}).click();await page.evaluate(()=>window.openPanel());await page.getByText('Estou verificando o período solicitado…',{exact:true}).waitFor();assert.equal(await page.evaluate(()=>window.posts),1);}
   if(i===2){await page.evaluate(()=>window.failNext=true);await page.waitForFunction(()=>window.failedReads===1);}
   await page.evaluate(()=>window.finish());await page.getByText('Prévia disponível para conferência.',{exact:true}).last().waitFor();await page.waitForFunction(()=>!document.querySelector('[aria-label="Enviar"]').disabled);
   assert.equal(await page.evaluate(()=>window.posts),i);assert.equal(await page.locator('.argws-prose img').count(),0);
   if(i>1)assert.equal(await input.inputValue(),'Rascunho da próxima mensagem');
  }
  await page.screenshot({path:`dist/ui/live-chat-${width}.png`});
  await input.fill('Pedido para interromper');await send.click();await page.getByRole('button',{name:'Interromper resposta'}).click();await page.waitForFunction(()=>!document.querySelector('[aria-label="Enviar"]').disabled);
  for(const size of [{width:844,height:390},{width:320,height:640}]){await page.setViewportSize(size);await page.waitForTimeout(50);const b=await page.getByLabel('Conversa com o assistente').boundingBox();assert(b.x>=0&&b.y>=0&&b.x+b.width<=size.width+1&&b.y+b.height<=size.height+1,JSON.stringify(b));assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);}
  await input.press('Escape');assert.equal(await page.locator('.argws-operator').count(),0);assert.deepEqual(errors,[]);await page.close();
 }
 console.log('Live chat: desktop/mobile, three sends, partial response, editable draft, remount without resend, reconnect, cancellation, safe formatting, drag/resize/expand and viewport bounds passed.');
}finally{await browser.close();}
