import {expect, test} from '@playwright/test'
import path from 'node:path'

const routes = [
  ['overview','Executive Overview','Portfolio wealth comparison'],
  ['economic','Economic Intelligence','Actual Treasury par yield observations'],
  ['credit','Credit Risk','Credit migration'],
  ['market','Market Risk','Realized loss and tail forecasts'],
  ['portfolio','Portfolio Intelligence','Efficient frontier'],
  ['stress','Stress Testing','Economic scenario paths'],
  ['anomaly','Anomaly Detection','Precision–recall curve'],
  ['operations','Model Operations','Alert and prediction drift'],
  ['research','Data & Research',null],
] as const

for (const [route,title,chart] of routes) {
  test(`${title} renders and refreshes`, async ({page})=>{
    const errors: string[]=[]
    page.on('pageerror', error=>errors.push(error.message))
    await page.goto('/'+route)
    await expect(page.getByRole('heading',{name:title,exact:true})).toBeVisible()
    await expect(page.getByRole('navigation',{name:'Primary navigation'}).getByRole('link',{name:title})).toHaveAttribute('aria-current','page')
    if(chart) await expect(page.getByRole('img',{name:chart,exact:true}).locator('canvas').first()).toBeVisible()
    else await expect(page.getByRole('heading',{name:'Profile and source fingerprints'})).toBeVisible()
    await expect(page.getByText('Loading research data…')).toHaveCount(0)
    await expect(page.locator('main [role=alert]')).toHaveCount(0)
    if(process.env.FRI_SCREENSHOTS) await page.screenshot({path:path.resolve(process.env.FRI_SCREENSHOTS,route+'.png')})
    await page.reload()
    await expect(page.getByRole('heading',{name:title,exact:true})).toBeVisible()
    expect(errors).toEqual([])
  })
}

test('profiles, chart controls, and keyboard navigation',async ({page})=>{
  await page.goto('/overview')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link',{name:'Skip to analysis'})).toBeFocused()
  await page.getByRole('combobox',{name:'Research profile'}).selectOption('development')
  await expect(page.getByText(/· Development$/)).toBeVisible()
  await page.getByRole('link',{name:'Market Risk',exact:true}).click()
  await expect(page).toHaveURL(/\/market$/)
  await expect(page.getByRole('combobox',{name:'Research profile'})).toHaveValue('development')
  await page.getByRole('combobox',{name:'Confidence'}).selectOption('0.99')
  await expect(page.getByRole('img',{name:'Realized loss and tail forecasts'})).toBeVisible()
  await page.locator('input[aria-label="From"]').fill('2099-01-01')
  await expect(page.getByText('No observations match the selected filters.').first()).toBeVisible()
})

test('portfolio allocation and stress calculators use the analytical API',async ({page})=>{
  await page.goto('/portfolio')
  await page.getByRole('button',{name:'Estimate risk'}).click()
  await expect(page.getByText(/Estimated daily return/)).toBeVisible()
  await page.getByLabel('SYN01 weight (%)').fill('12')
  await page.getByRole('button',{name:'Estimate risk'}).click()
  await expect(page.getByRole('alert')).toHaveText('Enter long-only weights totaling 100%.')
  await page.getByRole('button',{name:'Reset weights'}).click()
  await page.getByRole('link',{name:'Stress Testing',exact:true}).click()
  await page.getByRole('combobox',{name:'Scenario',exact:true}).selectOption('stagflation')
  await expect(page.getByRole('img',{name:'Economic scenario paths'})).toBeVisible()
  await page.getByRole('button',{name:'Reprice bond'}).click()
  await expect(page.getByText(/Exact change -7.79%/)).toBeVisible()
})

test('measured review capacity, budget and alert filtering',async ({page})=>{
  await page.goto('/anomaly')
  await page.getByRole('combobox',{name:'Research profile'}).selectOption('development')
  const budget = page.locator('section').filter({has:page.getByRole('heading',{name:'Alert review budget'})})
  await expect(budget.getByRole('cell',{name:'83',exact:true})).toBeVisible()
  await budget.getByLabel('Cost per review (USD)').fill('7')
  await expect(budget.getByRole('cell',{name:'$2,100',exact:true})).toBeVisible()
  await page.getByRole('button',{name:'Next',exact:true}).click()
  await expect(page.getByText(/16–30 of/)).toBeVisible()
  await page.getByLabel('Alert from').fill('2099-01-01')
  await expect(page.getByText('0 alerts')).toBeVisible()
})

test('metadata request failure and recovery',async ({page})=>{
  await page.route('**/api/v1/metadata',route=>route.fulfill({status:503,body:'{}'}))
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText('request could not be completed')
  await page.unroute('**/api/v1/metadata')
  await page.getByRole('button',{name:'Retry'}).click()
  await expect(page.getByRole('img',{name:'Portfolio wealth comparison'})).toBeVisible()
})

for(const [device,width,height] of [['tablet',820,1024],['mobile',390,844]] as const) {
  test(`${device} width, navigation and theme`,async ({page})=>{
    await page.setViewportSize({width,height})
    await page.goto('/')
    await expect(page.getByRole('img',{name:'Portfolio wealth comparison'})).toBeVisible()
    if(process.env.FRI_SCREENSHOTS) await page.screenshot({path:path.resolve(process.env.FRI_SCREENSHOTS,'overview-'+device+'.png')})
    await page.getByRole('button',{name:'Open navigation'}).click()
    await page.getByRole('link',{name:'Credit Risk',exact:true}).click()
    await expect(page).toHaveURL(/\/credit$/)
    await expect(page.getByRole('img',{name:'Credit migration'})).toBeVisible()
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await page.getByRole('button',{name:'Switch to light theme'}).click()
    await expect(page.locator('html')).toHaveAttribute('data-theme','light')
  })
}
