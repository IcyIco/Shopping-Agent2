// Run through backend/tests/browser_storefront.py against isolated local services.
const assert = require('node:assert/strict')
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright')
const { P4_WEB: base, P4_USER: user, P4_OWNER: owner, P4_PASS: password, P4_ORDER: order } = process.env

async function run() {
  for (let tries = 0; tries < 50; tries++) {
    try {
      if ((await fetch(base)).ok) break
    } catch {}
    await new Promise((resolve) => setTimeout(resolve, 120))
  }
  const browser = await chromium.launch({
    executablePath: process.env.BROWSER_EXECUTABLE,
    headless: true,
    args: ['--disable-background-networking', '--no-first-run', '--disk-cache-size=1'],
  })
  try {
    const page = await browser.newPage({ viewport: { width: 1240, height: 850 }, locale: 'zh-CN' })
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.setDefaultTimeout(12000)
    const button = (name) => page.getByRole('button', { name, exact: true })
    const visible = async (locator) => locator.first().waitFor({ state: 'visible' })
    const link = (name) => page.getByRole('link', { name, exact: true })
    const navigate = (path) => page.goto(base + path)
    async function enter(name, register = false) {
      if (register) await button('注册').click()
      await page.getByLabel('用户名', { exact: true }).fill(name)
      await page.getByLabel('密码', { exact: true }).fill(password)
      await page.locator('.auth-panel form button').click()
      await visible(link(name))
    }
    await navigate('/')
    await visible(page.getByText('120 件商品', { exact: true }))
    assert.equal(await page.locator('.grid .product-card').count(), 12)
    await button('耳机').click()
    await visible(page.locator('.category-strip button.active').filter({ hasText: '耳机' }))
    await page.getByLabel('搜索商品', { exact: true }).fill('Air Lite')
    await page.getByLabel('提交搜索').click()
    await page.locator('.product-name').filter({ hasText: '微岚 Air Lite' }).click()
    await page.waitForFunction(() =>
      Array.from(document.querySelectorAll('figure img')).some((i) => i.complete && i.naturalWidth > 0),
    )
    await button('收藏商品').click()
    await enter(user, true)
    await button('收藏商品').click()
    await visible(button('取消收藏'))
    await button('加入对比').click()
    await page.getByLabel('数量', { exact: true }).fill('2')
    await page.getByLabel('数量', { exact: true }).press('Tab')
    await visible(page.getByText('¥223.00', { exact: true }))
    await page.getByLabel('自行选券').check()
    await visible(page.getByText('¥258.00', { exact: true }))
    await navigate('/products/P102')
    // Compare selections are kept during in-app navigation.
    await button('加入对比').click()
    await link('← 返回商城').click()
    await page.getByLabel('搜索商品', { exact: true }).fill('Air Lite')
    await page.getByLabel('提交搜索').click()
    await page.locator('.product-name').filter({ hasText: '微岚 Air Lite' }).click()
    await button('加入对比').click()
    await link('商品对比 →').click()
    await visible(page.getByRole('cell', { name: '¥129.00', exact: true }))
    await visible(page.getByRole('cell', { name: '¥199.00', exact: true }))
    await link(user).click()
    await page.getByLabel('常用预算上限（元）').fill('260')
    await page.getByLabel('偏好品牌').fill('微岚')
    await page.getByLabel('耳机', { exact: true }).check()
    await button('保存偏好').click()
    await visible(page.getByText('偏好已保存，以后对话可使用'))
    await link('商品收藏').click()
    await visible(page.locator('.grid .product-name').filter({ hasText: '微岚' }))
    console.log('PASS 注册、搜索筛选、商品图文、收藏、比价、优惠组合及保存偏好')

    await link('AI 导购').click()
    await button('＋ 新建会话').click()
    await button('重命名').click()
    await page.getByLabel('会话标题').fill('通勤方案')
    await button('保存标题').click()
    const ask = async (text) => {
      await page.getByLabel('导购问题').fill(text)
      await button('发送 ↑').click()
    }
    await ask('比较两款耳机、试算优惠并查询尺寸退换政策')
    await visible(page.locator('.progress'))
    await visible(page.locator('.markdown strong').filter({ hasText: '已核对' }))
    await visible(page.locator('caption').filter({ hasText: '本轮商品对比' }))
    await visible(page.getByText('优惠 ¥35.00 · 应付 ¥223.00'))
    assert.ok((await page.locator('.chat-cards .product-card').count()) >= 2)
    await page.locator('.bubble summary').filter({ hasText: '引用来源' }).click()
    await visible(page.locator('blockquote').filter({ hasText: 'knowledge:' }))
    assert.match(await page.locator('.markdown').innerText(), /微岚/)
    await button('有帮助').click()
    await visible(page.locator('.feedback [aria-pressed=true]'))
    await page.reload()
    await visible(page.locator('.feedback [aria-pressed=true]'))
    assert.equal(await page.locator('.bubble.user').count(), 1)
    await ask('再次查询')
    await visible(page.locator('.bubble.assistant').nth(1).locator('strong'))
    await button('中断回答').click()
    await visible(page.getByText('已中断，可修改问题后重发'))
    await button('＋ 新建会话').click()
    await ask('新会话仍使用我的偏好')
    await visible(page.locator('.feedback'))
    assert.match(await page.locator('.markdown').innerText(), /微岚/)
    await ask('切换前的查询')
    await visible(page.locator('.bubble.assistant').nth(1).locator('strong'))
    await page.locator('.session-list button').filter({ hasText: '通勤方案' }).click()
    await visible(page.locator('.feedback [aria-pressed=true]'))
    assert.equal(await page.locator('.bubble.user').count(), 1)
    // The server committed the turn, but its terminal SSE event never reached the browser.
    await page.route(
      '**/api/chat/stream',
      async (route) => {
        const response = await route.fetch()
        const wire = await response.text()
        assert.ok(wire.includes('event: done'))
        await route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          body: wire.split('event: done')[0],
        })
      },
      { times: 1 },
    )
    await ask('恢复已保存的回答')
    await visible(page.getByText('已从会话历史恢复完整回答'))
    assert.equal(await page.getByLabel('导购问题').inputValue(), '')
    assert.equal(await page.locator('.bubble.user').count(), 2)
    await button('删除会话').click()
    await button('确认删除').click()
    await page
      .locator('.session-list button')
      .filter({ hasText: '通勤方案' })
      .waitFor({ state: 'detached' })
    console.log(
      'PASS 实时 Markdown、三专家工具、RAG 引用、结构化对比、反馈、跨会话偏好、中断与切换恢复',
    )

    await link(user).click()
    await link('订单与售后').click()
    await visible(page.getByText(/暂无订单/))
    await navigate('/orders/' + order)
    await visible(page.getByRole('alert').filter({ hasText: '订单不存在' }))
    await link(user).click()
    await button('退出登录').click()
    await link('登录 / 注册').click()
    await enter(owner)
    await link('我的收藏').click()
    await visible(page.getByText(/还没有收藏/))
    await link('导购偏好').click()
    await visible(page.getByLabel('偏好品牌'))
    assert.equal(await page.getByLabel('偏好品牌').inputValue(), '')
    await link('AI 导购').click()
    await ask('请为 ' + order + ' 准备换货')
    await page.getByRole('button', { name: '核对 ' + order + ' 售后草稿 →' }).click()
    await visible(button('确认提交模拟申请'))
    assert.equal(await page.getByLabel('申请原因').inputValue(), '尺寸不合适')
    await button('确认提交模拟申请').click()
    await button('模拟受理').click()
    await button('模拟完成').click()
    await visible(page.getByText('换货 · 已完成'))
    await page.reload()
    await visible(page.getByText('换货 · 已完成'))
    await page.setViewportSize({ width: 390, height: 844 })
    await link('寻物首页').click()
    await visible(page.locator('.product-name'))
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    await page.evaluate(() => sessionStorage.setItem('xunwu.access', 'expired-test-token'))
    await link('我的收藏').click()
    await visible(page.getByLabel('密码', { exact: true }))
    assert.equal(await page.evaluate(() => sessionStorage.getItem('xunwu.access')), null)
    assert.deepEqual(errors, [])
    console.log('PASS 跨账号隔离、模拟售后草稿/提交/受理/完成、移动布局和失效令牌恢复')
  } finally {
    await browser.close()
  }
}
run().catch((e) => {
  console.error(e.message)
  process.exitCode = 1
})
