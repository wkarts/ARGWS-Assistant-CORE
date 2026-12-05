// UI protocol fixtures only. Native writes are tested separately in Python/hosts.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {chromium} from 'playwright';
const browser=await chromium.launch({executablePath:process.env.TEST_CHROMIUM||undefined,args:['--no-sandbox']});
try{
 await mkdir('dist/ui',{recursive:true});
 for(const width of [1440,390]){
  const page=await browser.newPage({viewport:{width,height:900}});
  await page.route('https://assistant.test/**',route=>route.fulfill({body:'<main id="panel"></main>',contentType:'text/html'}));
  await page.goto('https://assistant.test/');
  await page.addStyleTag({path:'argws_assistant/assets/operator.css'});
  await page.addScriptTag({path:'argws_assistant/assets/operator.js'});
  await page.addScriptTag({path:'argws_assistant/assets/launcher.js'});
  await page.evaluate(()=>{
   let messages=[],conversation={id:'private',revision:1};window.calls=[];window.toggles=0;
   window.avatar=window.ARGWSLauncher.mount(document.body,{key:'test-user',toggle:()=>window.toggles++});
   window.panel=window.ARGWSOperator.mount(document.querySelector('#panel'),{docked:true,contextLabel:'Homologação · documentos fictícios',close:()=>window.panel.destroy(),request:async(path,options)=>{
    window.calls.push([path,options.method]);await new Promise(r=>setTimeout(r,100));
    if(path==='/catalog')return{ai:{enabled:true,configured:true,model:'gpt-protocol-fixture',allow_data:true,revision:1},operations:[{id:'test.list',title:'Consulta de ensaio',mode:'read',input_schema:{type:'object',properties:{}}}]};
    if(path==='/conversation')return{conversation,data_sharing_active:conversation.data_sharing?.enabled===true,messages,attachments:[],operations:[],notifications:[]};
    if(path==='/conversation/data-sharing'){conversation={...conversation,revision:conversation.revision+1,data_sharing:{enabled:options.body.enabled,configuration_revision:1}};return conversation;}
    if(path==='/monitors')return{items:[]};
    if(path==='/messages'){messages=[{id:'a',revision:1,role:'assistant',text:'Resposta fictícia para validar a interface.'},{id:'u',revision:1,role:'user',text:options.body.text,client_key:options.body.client_key}];return{};}
    throw Error('Unexpected transport call');
   }});
  });
  const send=page.getByRole('button',{name:'Enviar',exact:true});
  assert.equal(await send.isDisabled(),true);
  await page.getByRole('heading',{name:'Como posso ajudar?'}).waitFor();
  assert.equal(await page.getByLabel('Operação autorizada').isVisible(),false);
  assert.equal(await page.getByRole('button',{name:'Anexar arquivos',exact:true}).isVisible(),true);
  const consent=page.getByRole('checkbox',{name:/Permitir que o agente/});
  assert.equal(await consent.isChecked(),false);await consent.check();await page.waitForFunction(()=>!document.querySelector('.argws-operator').hasAttribute('aria-busy'));
  await page.getByLabel('Mensagem para o assistente').fill('Oi, como posso trabalhar aqui?');
  await page.getByLabel('Mensagem para o assistente').press('Enter');
  await page.getByText('Resposta fictícia para validar a interface.',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>window.calls.filter(([p,m])=>p==='/messages'&&m==='POST').length),1);
  assert.equal(await consent.isChecked(),true);await consent.uncheck();await page.waitForFunction(()=>!document.querySelector('.argws-operator').hasAttribute('aria-busy'));assert.equal(await consent.isChecked(),false);
  await page.screenshot({path:`dist/ui/chat-${width}.png`});
  await page.getByRole('button',{name:'Mais opções do assistente'}).click();
  assert.equal(await page.getByLabel('Operação autorizada').isVisible(),true);
  await page.getByLabel('Operação autorizada').selectOption('test.list');
  assert.equal(await page.evaluate(()=>{document.querySelector('.argws-share input').click();return document.querySelector('.argws-editor button').disabled;}),true);
  await page.waitForFunction(()=>!document.querySelector('.argws-editor button').disabled);
  await page.getByRole('button',{name:'Voltar à conversa'}).click();
  const avatar=page.getByRole('button',{name:'Abrir assistente',exact:true});
  // Default placement stays at the CSS corner across orientation/viewport changes.
  for(const viewport of [{width:1440,height:950},{width:390,height:844},{width:844,height:390},{width,height:900}]){
   await page.setViewportSize(viewport);await page.waitForTimeout(40);
   const position=await avatar.boundingBox();assert(position.x>viewport.width-100&&position.y>viewport.height-100);
   assert.equal(await avatar.evaluate(el=>el.style.left),'');
  }
  const before=await avatar.boundingBox();
  await page.mouse.move(before.x+25,before.y+25);await page.mouse.down();await page.mouse.move(before.x-100,before.y-160,{steps:10});await page.mouse.up();
  const after=await avatar.boundingBox();assert(after.x<before.x-50);assert.equal(await page.evaluate(()=>window.toggles),0);
  await page.waitForTimeout(450);await avatar.click();assert.equal(await page.evaluate(()=>window.toggles),1);
  await avatar.press('Alt+ArrowLeft');const moved=await avatar.boundingBox();assert(moved.x<=after.x);
  await page.setViewportSize({width:320,height:640});await page.waitForFunction(()=>{const r=document.querySelector('.argws-launcher').getBoundingClientRect();return r.x>=0&&r.right<=innerWidth&&r.y>=0&&r.bottom<=innerHeight;});const bounded=await avatar.boundingBox();assert(bounded.x>=0&&bounded.x+bounded.width<=320);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.getByLabel('Mensagem para o assistente').press('Escape');assert.equal(await page.locator('.argws-operator').count(),0);
  await page.close();
 }
 console.log('Desktop/mobile: conversational layout, + attachment, one message, draggable/keyboard avatar, viewport bounds and Escape passed.');
}finally{await browser.close();}
