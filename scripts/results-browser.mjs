// Synthetic host results: no private records and no provider network calls.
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
  await page.addStyleTag({path:'argws_assistant/assets/operator.css'});await page.addScriptTag({path:'argws_assistant/assets/operator.js'});
  await page.evaluate(()=>{
   window.downloads=[];window.requests=[];window.failDownload=true;
   const artifact={id:'private-id',sha256:'private-hash',created_at:12345,status:'ready',kind:'pdf',size:4096,name:'livro-entradas-2026-01.pdf'};
   const operations=[{id:'book',revision:1,title:'Livro de entradas · janeiro/2026',status:'completed',result:{artifact,download:'/api/artifacts/book/download',row_count:20,native_report:{kind:'fiscal-entries',company_id:3,start:'2026-01-01',end:'2026-01-31',totals:{total_amount:3500}},limitations:'Modelo em homologação.'}},
    {id:'students',revision:1,title:'Alunos da turma',status:'completed',result:{items:[{id:'student-private-id',name:'Aluno de ensaio',enrollment_number:'0001',status:'active'},{id:'student-other-id',name:'Outra pessoa',enrollment_number:'0002',status:'active'}],total:2}},
    {id:'empty',revision:1,title:'Pendências',status:'completed',result:{items:[],total:0}},
    {id:'pending',revision:1,title:'Outro documento',status:'queued',result:null},
    {id:'batch',revision:1,title:'Livros por competência',status:'completed',result:{periods:[{period:'2026-02',result:{artifact:{...artifact,name:'fevereiro.pdf'},download:'/api/artifacts/feb/download'}},{period:'2026-03',result:{artifact:{...artifact,name:'marco.pdf'},download:'/api/artifacts/march/download'}}]}}];
   window.panel=window.ARGWSOperator.mount(document.querySelector('#panel'),{docked:true,onSettings:()=>{throw Error('No configuration in chat');},download:async(path,name)=>{window.downloads.push([path,name]);await new Promise(r=>setTimeout(r,100));if(window.failDownload){window.failDownload=false;throw Error('Falha de conexão. Tente novamente.');}},request:async(path,opts)=>{
    window.requests.push([path,opts.method]);if(path==='/catalog')return{ai:{configured:true,enabled:true,model:'modelo de ensaio'},operations:[]};
    if(path==='/conversation')return{conversation:{id:'conversation',revision:1},messages:[{id:'a',revision:1,role:'assistant',text:'**Resultado da consulta**\n\n| Grupo | Registros |\n| --- | --- |\n| Alunos | 2 |',sources:[{title:'manual interno',path:'backend/private.py',version:'private-revision'}],operations:['book','students','empty','pending','batch']},{id:'b',revision:1,role:'assistant',text:'Registros encontrados\n```json\n{"items":[{"name":"Resposta estruturada","status":"ready"}]}\n```'}],operations,attachments:[],notifications:[]};
    if(path==='/messages')return new Promise(resolve=>{window.finishMessage=resolve;});if(path==='/monitors')return{items:[]};throw Error('Unexpected '+path);
   }});
  });
  const book=page.getByRole('button',{name:'Baixar livro-entradas-2026-01.pdf',exact:true});await book.waitFor();
  assert.equal(await page.locator('.argws-document').count(),3);
  assert.equal(await page.locator('.argws-table').count()>=3,true);
  const content=await page.locator('.argws-messages').innerText();
  for(const forbidden of ['private-id','private-hash','student-private-id','backend/private.py','Fontes consultadas','Resultado da aplicação','"items"'])assert(!content.includes(forbidden),forbidden);
  for(const expected of ['20','Aluno de ensaio','Nenhum registro encontrado','Modelo em homologação.','Resposta estruturada','01/01/2026'])assert(content.includes(expected),expected);
  await page.getByRole('button',{name:'Mais opções do assistente'}).click();assert.equal(await page.getByRole('button',{name:'Configurações de IA'}).count(),0);await page.getByRole('button',{name:'Voltar à conversa'}).click();
  await page.getByLabel('Mensagem para o assistente').fill('Continue a consulta');await page.getByLabel('Mensagem para o assistente').press('Enter');
  await page.waitForFunction(()=>typeof window.finishMessage==='function');assert.equal(await book.isDisabled(),false);
  await book.click();await page.getByText('Falha de conexão. Tente novamente.',{exact:true}).waitFor();assert.equal(await book.isDisabled(),false);await book.click();await page.getByText('Download iniciado',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>window.downloads.length),2);assert.equal(await page.evaluate(()=>window.requests.filter(([p])=>p==='/messages').length),1);
  await page.evaluate(()=>window.finishMessage({}));await page.waitForFunction(()=>!document.querySelector('.argws-operator').hasAttribute('aria-busy'));
  await page.locator('.argws-messages').evaluate(el=>{el.scrollTop=0;});await page.screenshot({path:`dist/ui/results-${width}.png`});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.close();
 }
 console.log('Results: readable tables, empty state, hidden internals/sources, no chat settings, multiple files and independent download/retry during send passed.');
}finally{await browser.close();}
