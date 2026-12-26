import {defineConfig} from '@playwright/test';
export default defineConfig({
  testDir:'./tests',
  timeout:45000,
  fullyParallel:false,
  use:{baseURL:'http://127.0.0.1:5173',headless:true,launchOptions:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:process.env.PLAYWRIGHT_SINGLE_PROCESS? ["--single-process","--no-zygote","--disable-gpu"]:[]}:{}},
  webServer:{command:'npm run dev',url:'http://127.0.0.1:5173',reuseExistingServer:process.env.ROOTSCOPE_REUSE_VITE==='1',timeout:45000},
  reporter:'list'
});
