import {test,expect} from '@playwright/test';
import fs from 'node:fs/promises';

test('list, search, sorting, pagination, local date and tenant switch',async({page})=>{
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'Certificates',exact:true})).toBeVisible();
  await expect(page.getByText('16 records')).toBeVisible();
  await expect(page.getByText('Page 1 of 2')).toBeVisible();
  await page.getByRole('button',{name:'Next',exact:true}).click();
  await expect(page.getByText('Page 2 of 2')).toBeVisible();
  await page.getByLabel('Search certificates').fill('Sam');
  await expect(page.getByText('1 records')).toBeVisible();
  await expect(page.getByText('Page 1 of 1')).toBeVisible();
  await expect(page.getByRole('cell',{name:'2026-01-11 00:30',exact:true})).toBeVisible();
  await page.getByLabel('Search certificates').fill('missing-learner');
  await expect(page.getByText('No certificates found')).toBeVisible();
  await page.getByLabel('Search certificates').fill('');
  await page.getByLabel('Sort field').selectOption('learner');
  await page.getByRole('button',{name:'Toggle sort direction'}).click();
  await expect(page.locator('tbody tr').first()).toContainText('Fixture Learner 20');
  await page.screenshot({path:'../verification/desktop.png',fullPage:true});
  await page.getByLabel('Actor',{exact:true}).selectOption('1');
  await expect(page.locator('td.learner').filter({hasText:'Casey Jones'})).toBeVisible();
  await expect(page.getByRole('cell',{name:'2026-01-10 21:30',exact:true})).toBeVisible();
  await expect(page.getByText('Sam Rivera',{exact:true})).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('bulk issue disables double submission; failed transport reuses the key',async({page})=>{
  await page.goto('/');
  await page.getByLabel('Course',{exact:true}).selectOption({label:'Safety 101'});
  const keys=[];let release;const gate=new Promise(resolve=>release=resolve);
  await page.route('**/api/courses/1/issue',async route=>{
    keys.push(route.request().headers()['idempotency-key']);
    if(keys.length===1){await gate;const response=await route.fetch();expect(response.status()).toBe(200);await route.abort('failed');}
    else await route.continue();
  });
  const button=page.getByRole('button',{name:'Issue eligible learners'});
  await button.evaluate(el=>{el.click();el.click();});
  await expect(page.getByRole('button',{name:'Issuing…'})).toBeDisabled();
  await expect(page.getByText('Issuance in progress. Please wait.')).toBeVisible();
  release();
  await expect(page.getByRole('button',{name:'Retry same operation'})).toBeVisible();
  await page.getByRole('button',{name:'Retry same operation'}).click();
  await expect(page.getByText('Operation completed',{exact:true})).toBeVisible();
  await expect(page.getByText('1 issued · 2 skipped · 0 failed')).toBeVisible();
  expect(keys).toHaveLength(2);expect(keys[0]).toBe(keys[1]);
  await expect(page.locator('td.learner').filter({hasText:'Alex Lee'})).toBeVisible();
});

test('detail, cancel, revoke and audit persist after reload',async({page})=>{
  await page.goto('/');
  await page.getByLabel('Search certificates').fill('Sam');
  await page.getByRole('button',{name:'View certificate for Sam Rivera'}).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByText('DEMO-1-0001',{exact:true}).last()).toBeVisible();
  let mutations=0;page.on('request',r=>{if(r.url().endsWith('/revoke'))mutations++;});
  await page.getByRole('button',{name:'Revoke certificate',exact:true}).click();
  await page.getByRole('button',{name:'Cancel',exact:true}).click();
  expect(mutations).toBe(0);
  await page.getByRole('button',{name:'Revoke certificate',exact:true}).click();
  await page.getByRole('button',{name:'Confirm revocation'}).click();
  await expect(page.getByRole('dialog').locator('.badge')).toHaveText('REVOKED');
  await expect(page.getByRole('dialog').locator('.audit li')).toHaveCount(2);
  expect(mutations).toBe(1);
  await page.reload();
  await page.getByLabel('Search certificates').fill('Sam');
  await expect(page.getByRole('cell',{name:'Revoked',exact:true})).toBeVisible();
});

test('export preserves search and sort, includes all pages',async({page})=>{
  await page.goto('/');
  await page.getByLabel('Search certificates').fill('Fixture');
  await page.getByLabel('Sort field').selectOption('learner');
  await page.getByRole('button',{name:'Toggle sort direction'}).click();
  await expect(page.getByText('15 records')).toBeVisible();
  const downloadPromise=page.waitForEvent('download');
  await page.getByRole('button',{name:'Export CSV'}).click();
  const download=await downloadPromise;
  const text=await fs.readFile(await download.path(),'utf8');
  const lines=text.trim().split(/\r?\n/);
  expect(lines).toHaveLength(16);
  expect(lines[1]).toContain('Fixture Learner 20');expect(lines[15]).toContain('Fixture Learner 34');
  expect(text).not.toContain('DEMO-');
});

test('loading, server error and retry are visible',async({page})=>{
  let release;const gate=new Promise(resolve=>release=resolve);let calls=0;
  await page.route('**/api/certificates?*',async route=>{
    calls++;
    if(calls===1){await gate;await route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({error:'Test service unavailable'})});}
    else await route.continue();
  });
  await page.goto('/');
  await expect(page.getByText('Loading certificates…')).toBeVisible();release();
  await expect(page.getByRole('alert')).toContainText('Test service unavailable');
  await page.getByRole('button',{name:'Retry list'}).click();
  await expect(page.locator('tbody tr').first()).toBeVisible();
});

test('late East response cannot replace West data',async({page})=>{
  let release;const gate=new Promise(resolve=>release=resolve);let eastSeen;
  const seen=new Promise(resolve=>eastSeen=resolve);
  await page.route('**/api/certificates?*',async route=>{
    if(route.request().headers().authorization==='Bearer east-demo-token'){
      const response=await route.fetch();eastSeen();await gate;
      try{await route.fulfill({response});}catch{/* Actor change aborts the old request. */}
    }else await route.continue();
  });
  await page.goto('/');await seen;
  await page.getByLabel('Actor',{exact:true}).selectOption('1');
  await expect(page.locator('td.learner').filter({hasText:'Casey Jones'})).toBeVisible();release();
  await expect(page.getByText('1 records')).toBeVisible();
  await expect(page.locator('td.learner').filter({hasText:'Sam Rivera'})).toHaveCount(0);
});

test('mobile viewport keeps primary workflows usable',async({page})=>{
  await page.setViewportSize({width:390,height:844});await page.goto('/');
  await expect(page.getByRole('button',{name:'Issue eligible learners'})).toBeVisible();
  await expect(page.locator('tbody tr').first()).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.screenshot({path:'../verification/mobile.png',fullPage:true});
});

test('successful revocation stays revoked if subsequent detail reads fail',async({page})=>{
  await page.goto('/');
  await page.getByLabel('Actor',{exact:true}).selectOption('1');
  await page.getByRole('button',{name:'View certificate for Casey Jones'}).click();
  await expect(page.getByRole('dialog').locator('.badge')).toHaveText('ACTIVE');
  // Initial detail succeeded. A separate refresh is now unavailable.
  await page.route('**/api/certificates/2',route=>route.fulfill({
    status:503,contentType:'application/json',body:JSON.stringify({error:'Detail temporarily unavailable'}),
  }));
  await page.getByRole('button',{name:'Revoke certificate',exact:true}).click();
  await page.getByRole('button',{name:'Confirm revocation'}).click();
  await expect(page.getByRole('dialog').locator('.badge')).toHaveText('REVOKED');
  await expect(page.getByRole('dialog').locator('.audit li')).toHaveCount(2);
  await expect(page.getByRole('button',{name:'Revoke certificate',exact:true})).toHaveCount(0);
});
