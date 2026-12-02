"""Real Chrome checks, including contrast sampled throughout appearance changes."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shopimpact.theme import PALETTES
OUTPUT = ROOT / 'test-results'
OUTPUT.mkdir(exist_ok=True)

# Composite CSS backgrounds through the ancestor chain, then audit the actual
# foregrounds, rather than assuming that a primary button implies readable text.
AUDIT = r'''() => {
  const rgba = s => {let a=(s.match(/[\d.]+/g)||[]).map(Number);if(s.startsWith('color(srgb ')) a=a.map((v,i)=>i<3?v*255:v);
    return a.length>=3?[a[0],a[1],a[2],a.length>3?a[3]:1]:[0,0,0,0]};
  const over=(a,b)=>a.slice(0,3).map((v,i)=>v*a[3]+b[i]*(1-a[3]));
  const lum=a=>a.map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((n,v,i)=>n+v*[.2126,.7152,.0722][i],0);
  window.auditContrast=()=>{
    const base=rgba(getComputedStyle(document.querySelector('.stApp')).backgroundColor),bad=[];
    for(const e of document.querySelectorAll('h1,h2,h3,p,small,.si-impact,[role="combobox"],[role="spinbutton"],[data-testid="stMetricValue"],[style*="color:"]')){
      const r=e.getBoundingClientRect();if(!r.width||!r.height||r.bottom<0||r.top>innerHeight||getComputedStyle(e).visibility==='hidden')continue;
      if(e.closest('button:disabled,[aria-disabled="true"]'))continue;
      let fg=rgba(getComputedStyle(e).color);if(fg[3]===0)continue;
      const layers=[];let opacity=1;for(let p=e;p;p=p.parentElement){const s=getComputedStyle(p);layers.push(rgba(s.backgroundColor));opacity*=+s.opacity;}
      if(opacity===0)continue;fg[3]*=opacity;
      let bg=base.slice(0,3);for(const layer of layers.reverse())bg=over(layer,bg);
      fg=over(fg,bg);const a=lum(fg),b=lum(bg),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
      const large=(parseFloat(getComputedStyle(e).fontSize)>=24),minimum=large?3:4.5;
      if(ratio<minimum-.02)bad.push({text:(e.textContent||e.value||e.getAttribute('aria-label')||'').trim().slice(0,65),ratio:+ratio.toFixed(2),foreground:fg,background:bg});
    }return bad;
  };
  window.startContrastWatch=()=>{window.contrastFailures=[];window.contrastRunning=true;const until=performance.now()+1500;
    function frame(){const bad=window.auditContrast();if(bad.length&&window.contrastFailures.length<15)window.contrastFailures.push(...bad.slice(0,3));
      if(performance.now()<until)requestAnimationFrame(frame);else window.contrastRunning=false;}requestAnimationFrame(frame);};
}'''


def capture(page, name):
    page.evaluate("""window.scrollTo(0,0);document.querySelector('[data-testid="stMain"]')?.scrollTo(0,0);
      const sidebar=document.querySelector('[data-testid="stSidebar"]');
      if(sidebar)for(const e of [sidebar,...sidebar.querySelectorAll('div')])
        if(/auto|scroll/.test(getComputedStyle(e).overflowY))e.scrollTo(0,0);""")
    data = page.screenshot(path=str(OUTPUT / (name + '.png')), animations='disabled')
    image = Image.open(io.BytesIO(data)).convert('RGB')
    image.thumbnail((1240, 1000))
    buffer = io.BytesIO()
    image.save(buffer, format='JPEG', quality=82)
    print('PREVIEW:' + name + ':' + base64.b64encode(buffer.getvalue()).decode(), flush=True)


def healthy(page):
    assert page.locator('[data-testid="stException"]').count() == 0, page.locator('body').inner_text()


def switch(page, mode):
    page.evaluate('window.startContrastWatch()')
    page.get_by_text(mode, exact=True).click()
    page.wait_for_function('(expected)=>getComputedStyle(document.documentElement).getPropertyValue("--si-page").trim()===expected',
                           arg=PALETTES[mode == 'Midnight']['page'])
    page.wait_for_function('window.contrastRunning===false')
    failures = page.evaluate('window.contrastFailures')
    assert not failures, json.dumps({'mode': mode, 'failures': failures})
    healthy(page)


server = subprocess.Popen([sys.executable, '-m', 'streamlit', 'run', 'ShopImpactAI.py',
    '--server.address', '127.0.0.1', '--server.port', '8519', '--server.headless', 'true',
    '--server.fileWatcherType', 'none'], cwd=ROOT, stdout=subprocess.DEVNULL)
try:
    for attempt in range(100):
        try:
            with urlopen('http://127.0.0.1:8519/_stcore/health', timeout=1) as response:
                if response.status == 200:
                    break
        except OSError:
            time.sleep(.2)
    else:
        raise RuntimeError('Test server did not start')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True,
                                             args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        page = browser.new_page(viewport={'width': 1600, 'height': 1100}, device_scale_factor=1)
        page.goto('http://127.0.0.1:8519')
        page.get_by_role('heading', name='Sign in to ShopImpact').wait_for()
        assert page.get_by_role('button', name='Sign in', exact=True).is_disabled()
        page.get_by_text('Create account', exact=True).click()
        page.get_by_role('textbox', name='Name', exact=True).wait_for()
        page.get_by_role('button', name='Explore the demo').click()
        page.locator('.si-hero').wait_for()
        backdrop = page.locator('.si-earth-scene[data-ready="true"]')
        backdrop.wait_for()
        assert backdrop.get_attribute('data-yaw') == '-0.52'
        assert backdrop.get_attribute('data-texture') == 'blue-marble'
        expect(backdrop).to_have_attribute('data-wide', '1')
        page.wait_for_function('''() => {
          const globe = document.querySelector('.si-earth-scene[data-wide="1"]');
          return globe && Math.abs(globe.getBoundingClientRect().width / globe.clientWidth - .66) < .01;
        }''')
        assert backdrop.locator('canvas').evaluate('''e => {
          const fullSize = Math.min(1440, e.clientWidth * Math.min(devicePixelRatio, 2));
          return e.width === e.height && e.width >= fullSize * .33 - 1 && e.width <= fullSize + 1;
        }''')
        mascot = page.locator('.si-earth-model[data-ready="true"] canvas')
        mascot.wait_for()
        mascot.focus()
        mascot.press('ArrowRight')
        mascot.dblclick()
        page.locator('.si-earth-model[data-celebrating="true"] i').first.wait_for()
        page.get_by_text('Load demo data', exact=True).click()
        page.locator('.si-hero small').filter(has_text='9 purchases').wait_for()
        page.locator('.si-earth-card').get_by_text('kg CO₂e estimated this month', exact=False).wait_for()
        page.evaluate(AUDIT)
        assert page.locator('.si-float-card').count() == 3
        assert page.locator('.si-hero').evaluate('(e)=>getComputedStyle(e).backdropFilter') != 'none'
        for mode in ['Midnight', 'Daylight']:
            switch(page, mode)
        assert float(backdrop.evaluate('(e) => getComputedStyle(e).opacity')) >= .85
        capture(page, 'daylight-overview')
        switch(page, 'Midnight')
        capture(page, 'midnight-overview')
        backdrop.locator('canvas').evaluate('(canvas) => { window.overviewEarthCanvas = canvas; }')
        page.evaluate('''() => {
          const deadline = performance.now() + 12000;
          window.earthZoomFrames = [];
          const sample = () => {
            const globe = document.querySelector('.si-earth-scene[data-zooming="in"]');
            const view = document.querySelector('.st-key-page_transition_Discover');
            if (globe && view) {
              const scale = globe.getBoundingClientRect().width / globe.clientWidth;
              const reveal = parseFloat(getComputedStyle(view).getPropertyValue('--si-globe-reveal'));
              window.earthZoomFrames.push({scale,reveal});
            }
            if (performance.now() < deadline) requestAnimationFrame(sample);
          };
          requestAnimationFrame(sample);
        }''')
        page.get_by_text('Discover products', exact=True).click()
        page.get_by_text('Your smart matches', exact=True).wait_for()
        close_up = page.locator('.si-earth-scene[data-ready="true"][data-yaw="0.47"]')
        close_up.wait_for()
        assert close_up.locator('canvas').evaluate('(canvas) => canvas === window.overviewEarthCanvas')
        page.wait_for_function('''() => {
          const globe = document.querySelector('.si-earth-scene[data-yaw="0.47"][data-ready="true"]');
          return globe && !globe.dataset.zooming && Math.abs(globe.getBoundingClientRect().width / globe.clientWidth - 1) < .01;
        }''')
        frames = page.evaluate('window.earthZoomFrames')
        assert any(.69 < frame['scale'] < .98 and frame['reveal'] > .10 for frame in frames), frames
        assert page.locator('.st-key-page_transition_Discover').evaluate(
            "(e) => +getComputedStyle(e).getPropertyValue('--si-globe-reveal')") == 0
        healthy(page)
        assert not page.evaluate('window.auditContrast()'), page.evaluate('window.auditContrast()')
        capture(page, 'midnight-discover')
        page.get_by_role('combobox', name='Match category', exact=True).click()
        page.get_by_role('option', name='Electronics', exact=True).click()
        expect(page.get_by_text('View pick', exact=True)).to_have_count(5)
        page.get_by_text('View pick', exact=True).first.click()
        product_details = page.locator('#si-jump-product-details')
        expect(product_details).to_be_in_viewport(ratio=0.9)
        expect(product_details).to_be_focused()
        page.get_by_text('Back to catalog', exact=True).click()
        catalog = page.locator('#si-jump-catalog')
        expect(catalog).to_be_in_viewport(ratio=0.9)
        page.get_by_role('button', name='View product details', exact=True).first.click()
        expect(product_details).to_have_text('Certified refurbished smartphone')
        expect(product_details).to_be_in_viewport(ratio=0.9)
        expect(product_details).to_be_focused()

        sidebar = page.locator('[data-testid="stSidebar"]')
        sidebar.get_by_text('Swap studio', exact=True).click()
        page.get_by_text('Add this scenario to the basket', exact=True).click()
        expect(page.locator('#si-jump-comparison-basket')).to_be_in_viewport(ratio=0.9)
        page.get_by_text('See products in this category', exact=True).click()
        expect(page.locator('#si-jump-smart-matches')).to_be_in_viewport(ratio=0.9)
        expect(page.get_by_text('View pick', exact=True)).to_have_count(5)
        sidebar.get_by_text('Log a purchase', exact=True).click()
        page.get_by_role('textbox', name='Product', exact=True).wait_for()
        for mode in ['Daylight', 'Midnight']:
            switch(page, mode)
        capture(page, 'midnight-form')
        combo = page.get_by_role('combobox', name='Category', exact=True)
        combo.click()
        page.get_by_role('option', name='Electronics', exact=True).wait_for()
        assert not page.evaluate('window.auditContrast()'), page.evaluate('window.auditContrast()')
        capture(page, 'midnight-dropdown')
        page.keyboard.press('Escape')
        page.get_by_text('Organic pantry', exact=True).click()
        page.get_by_text('0.96 kg CO₂e', exact=True).wait_for()
        price = page.get_by_role('spinbutton', name='Price ($)')
        price.fill('50')
        price.press('Enter')
        page.get_by_text('2.00 kg CO₂e', exact=True).wait_for()
        page.get_by_text('Add to my impact log', exact=True).click()
        leaf = page.get_by_text('A Turtle leaf for your lower-impact choice', exact=True)
        leaf.wait_for()
        page.wait_for_function('''Array.from(document.querySelectorAll('[data-testid="stImage"] img'))
            .some(img => img.complete && img.naturalWidth > 0 &&
                img.closest('[data-testid="stImage"]').textContent.includes('A Turtle leaf'))''')
        page.get_by_text('Seasonal produce box added to your impact log.', exact=True).wait_for(state='hidden')
        capture(page, 'turtle-purchase')
        sidebar.get_by_text('Decision lab', exact=True).click()
        page.get_by_text('A little pause. A better decision.', exact=True).wait_for()
        idea = page.get_by_role('textbox', name='What caught your eye?', exact=True)
        idea.fill('A useful jacket')
        idea.press('Enter')
        expect(page.locator('.si-decision-result')).to_contain_text('A useful jacket')
        page.get_by_role('combobox', name='Purchase category', exact=True).click()
        page.get_by_role('option', name='Sustainable apparel / second-hand', exact=True).click()
        page.get_by_text('Save a pause plan', exact=True).click()
        page.get_by_text('Saved. Revisit on', exact=False).wait_for()
        page.get_by_text('Open my wishlist', exact=True).click()
        expect(page.locator('#si-jump-wishlist-ideas')).to_be_in_viewport(ratio=0.9)
        sidebar.get_by_text('Decision lab', exact=True).click()
        expect(page.get_by_role('heading', name='A little pause. A better decision.')).to_be_in_viewport(ratio=0.9)
        healthy(page)
        assert not page.evaluate('window.auditContrast()'), page.evaluate('window.auditContrast()')
        caption = page.get_by_text('Explore cost per use, check your budget, and give a purchase time before you decide.', exact=True)
        print('CAPTION:' + json.dumps(caption.evaluate('e=>{const a=[];for(let p=e;p&&a.length<5;p=p.parentElement){const s=getComputedStyle(p);a.push({tag:p.tagName,testid:p.dataset.testid,color:s.color,opacity:s.opacity});}return a;}')), flush=True)
        capture(page, 'decision-lab')
        sidebar.get_by_text('Overview', exact=True).click()
        page.locator('.si-hero').wait_for()
        collapse = page.locator('[data-testid="stSidebarCollapseButton"] button')
        if collapse.count() and collapse.is_visible():
            collapse.click()
        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_timeout(350)
        healthy(page)
        width = page.evaluate('({viewport:innerWidth,document:document.documentElement.scrollWidth})')
        assert width['document'] <= width['viewport'] + 2, width
        page.wait_for_function('''() => {
          const globe = document.querySelector('.si-earth-scene[data-wide="1"]');
          return globe && Math.abs(globe.getBoundingClientRect().width / globe.clientWidth - .66) < .01;
        }''')
        planet = backdrop.bounding_box()
        assert planet['x'] + .07 * planet['width'] >= 0, planet
        assert planet['x'] + .93 * planet['width'] <= width['viewport'], planet
        hidden_values = page.locator('.si-hero-art').evaluate('''root=>{
          const cards=[...root.querySelectorAll('.si-float-card')],bad=[];
          cards.forEach((card,i)=>{const a=card.querySelector('strong').getBoundingClientRect();
            cards.slice(i+1).forEach(other=>{const b=other.getBoundingClientRect();
              if(Math.min(a.right,b.right)>Math.max(a.left,b.left)+2&&Math.min(a.bottom,b.bottom)>Math.max(a.top,b.top)+2)bad.push(card.textContent);});});return bad;}''')
        assert not hidden_values, hidden_values
        capture(page, 'mobile-midnight')
        page.emulate_media(reduced_motion='reduce')
        assert page.locator('.si-sphere').evaluate('(e)=>getComputedStyle(e).animationName') == 'none'
        assert page.locator('.si-marquee-track').evaluate('(e)=>getComputedStyle(e).animationName') == 'none'
        page.get_by_text('Quick actions', exact=True).click()
        page.get_by_text('Explore smart matches', exact=True).click()
        close_up.wait_for()
        assert close_up.get_attribute('data-zooming') is None
        planet = close_up.bounding_box()
        visible_globe_width = (width['viewport'] - planet['x'] - .07 * planet['width']) / (.86 * planet['width'])
        assert .55 <= visible_globe_width <= .65, (planet, visible_globe_width)
        browser.close()
    print('Chrome passed: glass, repeated switching with frame-sampled contrast, dropdowns, Decision lab, mobile and reduced motion.', flush=True)
finally:
    server.terminate()
    server.wait(timeout=10)
