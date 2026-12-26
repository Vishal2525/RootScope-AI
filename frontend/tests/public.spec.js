import {test,expect} from '@playwright/test';
test('public navigation and simulation stay offline',async({page})=>{
 test.setTimeout(90000);
 const requests=[];
 page.on('request',r=>{if(r.url().includes('/api/'))requests.push(r.url())});
 await page.goto('/');
 for(const width of [1440,1280,768,390]){
  await page.setViewportSize({width,height:900});
  await page.evaluate(()=>document.fonts.ready);
  await expect(page.locator('.site-header').getByText('Sign In')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  if(process.env.CAPTURE)await page.screenshot({path:'../screenshots/home-'+width+'.png'});
 }
 await page.getByRole('button',{name:'Navigation menu'}).click();
 await page.getByRole('link',{name:'FAQ'}).click();
 await page.setViewportSize({width:1440,height:900});
 for(const id of ['features','how','agents','architecture','faq']){
  await page.locator('.site-header a[href="#'+id+'"]').click();
  await expect(page).toHaveURL(new RegExp('#'+id+'$'));
 }
 for(const b of await page.locator('.agent-tree button,.architecture button,.switcher button').all()){
   await b.click();await expect(b).toHaveAttribute('aria-pressed','true');
 }
 for(const q of await page.locator('summary').all()){await q.click();await q.click()}
 await page.getByText('Explore Live Demo').click();
 await page.getByText('Start investigation').click();
 await expect(page.getByText('Investigating…')).toBeVisible();
 await expect(page.getByText(/Likely cause/)).toBeVisible({timeout:12000});
 await page.getByText(/payment.log · lines 41/).click();
 await expect(page.getByText(/DB_CONN_TIMEOUT/)).toBeVisible();
 await page.locator('.demo-tabs').getByRole('button',{name:'Remediation',exact:true}).click();
 await expect(page.getByText(/Inspect long-running/)).toBeVisible();
 await page.getByRole('button',{name:'Documentation'}).click();
 await page.getByRole('button',{name:'Close',exact:true}).click();
 await page.getByRole('button',{name:'Terms'}).click();
 await page.getByRole('button',{name:'Close',exact:true}).click();
 await page.locator('.site-header .square').first().click();
 await expect(page.locator('html')).toHaveAttribute('data-theme','light');
 expect(requests).toEqual([]);
});
test('protected routes, recovery and auth navigation',async({page})=>{
 await page.goto('/dashboard');await expect(page).toHaveURL(/login$/);
 for(const path of ['login','signup','forgot-password','reset-password']){
  await page.goto('/'+path);
  for(const width of [1440,390]){
   await page.setViewportSize({width,height:900});
   await expect(page.locator('h1')).toBeVisible();
   expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
   if(process.env.CAPTURE)await page.screenshot({path:'../screenshots/'+path+'-'+width+'.png'});
  }
 }
 await page.route('**/api/auth/*',r=>r.fulfill({json:{message:'Check your email'}}));
 await page.goto('/');await page.getByText('Get Started Free').click();
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByText('Forgot password?').click();
 await page.getByLabel('Email address').fill('demo@example.test');
 await page.getByText('Send reset code').click();
 await page.getByLabel('Reset code').fill('test-only');
 await page.getByLabel('New password').fill('Sample!password');
 await page.getByLabel('Confirm password').fill('Sample!password');
 await page.getByRole('button',{name:'Reset password'}).click();
 await expect(page).toHaveURL(/login$/);
});
