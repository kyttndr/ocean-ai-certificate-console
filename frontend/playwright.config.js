import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const python=path.join(root,'.venv',process.platform==='win32'?'Scripts/python.exe':'bin/python');
export default defineConfig({
  testDir:'./tests',workers:1,timeout:20000,
  use:{baseURL:'http://127.0.0.1:8011',browserName:'chromium',viewport:{width:1440,height:1000},timezoneId:'America/Los_Angeles',screenshot:'only-on-failure',trace:'retain-on-failure'},
  reporter:[['list'],['json',{outputFile:'../verification/ui-results.json'}]],
  webServer:{command:`"${python}" scripts/ui_server.py`,cwd:root,url:'http://127.0.0.1:8011',reuseExistingServer:false,timeout:15000},
});
