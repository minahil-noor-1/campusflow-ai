"""Optional browser smoke test. Run against a started CampusFlow server.
Requires Python playwright + installed Chromium, or CHROMIUM_PATH.
Does not require Playwright for the application itself.
Only use a temporary server runtime: tests submit a fictional co-pilot rating.
"""
import hashlib
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

URL = os.environ.get("CAMPUSFLOW_URL", "http://127.0.0.1:8011")
THEMES = ["evergreen","ocean","amber","crimson","iris","graphite","porcelain","sky","sand","rose","lilac","sage"]
SHOT = os.environ.get("CAMPUSFLOW_SCREENSHOTS")
def screenshot(page,name):
    if SHOT:
        Path(SHOT).mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(Path(SHOT)/f'{name}.png'))

def luminance(color):
    values=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    return sum(w*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4) for w,v in zip((.2126,.7152,.0722),values))

def ratio(a,b):
    x,y=sorted((luminance(a),luminance(b)))
    return (y+.05)/(x+.05)

with sync_playwright() as p:
    kwargs={"headless":True}
    if os.environ.get("CHROMIUM_PATH"):
        kwargs.update(executable_path=os.environ["CHROMIUM_PATH"],args=["--no-sandbox","--disable-dev-shm-usage","--single-process","--no-zygote"])
    browser=p.chromium.launch(**kwargs)
    page=browser.new_page(viewport={'width':1440,'height':1000})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('console',lambda msg:errors.append(msg.text) if msg.type=='error' and 'validateDOMNesting' in msg.text else None)
    page.goto(URL)
    expect(page.get_by_role('link',name='Simulation',exact=True)).to_have_attribute('aria-current','page')
    expect(page.locator('.map-viewport canvas')).to_be_visible(timeout=30000)
    assert page.locator('html').get_attribute('data-theme')=='evergreen'
    canvas=page.locator('.map-viewport canvas')
    first=canvas.evaluate('(c)=>c.toDataURL()')
    screenshot(page,'simulation-evergreen')
    # Playback is above the map and visible on an ordinary laptop viewport.
    page.set_viewport_size({'width':1366,'height':768})
    play=page.get_by_role('button',name='Play simulation',exact=True)
    assert play.bounding_box()['y']+play.bounding_box()['height']<=768
    slider=page.locator('.playback input[type=range]')
    initial=slider.input_value()
    page.get_by_role('button',name='Next minute').click()
    expect(slider).not_to_have_value(initial)
    page.get_by_role('button',name='Restart run').click()
    expect(slider).to_have_value(initial)
    page.get_by_role('button',name='Inspect Finance',exact=True).click()
    expect(page.get_by_role('button',name='Inspect Finance',exact=True)).to_have_attribute('aria-pressed','true')
    # Restore the default agent selection and a consistent initial frame for theme checks.
    page.reload()
    expect(canvas).to_be_visible(timeout=30000)
    page.set_viewport_size({'width':1440,'height':1000})
    def mode(name):
        link=page.get_by_role('link',name=name,exact=True);link.click();expect(link).to_have_attribute('aria-current','page')
    def group(name):page.get_by_role('button',name=name,exact=True).click()
    def tool(scope,id):
        b=page.locator(f'#{scope}-tab-{id}')
        b.click();expect(b).to_have_attribute('aria-selected','true')
        expect(page.locator(f'#{scope}-panel-{id}')).to_be_visible()
    def appearance(theme):
        button=page.get_by_role('button',name='Change theme, current',exact=False);button.click()
        modal=page.locator('.theme-dialog')
        expect(modal).to_be_visible()
        expect(modal.get_by_role('radio')).to_have_count(12)
        modal.locator(f'label:has(input[value="{theme}"])').click()
        expect(page.locator('html')).to_have_attribute('data-theme',theme)
        expect(modal.locator(f'input[value="{theme}"]')).to_be_checked()
        if theme=='ocean':screenshot(page,'theme-picker')
        modal.get_by_role('button',name='Done',exact=True).click()
        expect(button).to_be_focused()
    colors=set();paint=set()
    minimum=100
    token_names=['--bg','--top','--panel','--panel-subtle','--raised','--accent-soft','--text','--muted','--quiet','--accent','--accent-text','--mint','--amber','--danger','--map-text','--map-ground','--map-route','--map-walking','--map-queued','--map-serving','--control-line']
    for theme in THEMES:
        appearance(theme)
        c=page.evaluate('(names)=>Object.fromEntries(names.map(n=>[n,getComputedStyle(document.documentElement).getPropertyValue(n).trim()]))',token_names)
        colors.add((c['--bg'],c['--accent']))
        for fg in ('--text','--muted','--quiet','--accent'):
            for bg in ('--bg','--top','--panel','--panel-subtle','--raised','--accent-soft'):
                r=ratio(c[fg],c[bg]);minimum=min(minimum,r)
                assert r>=4.5,(theme,fg,bg,r)
        assert ratio(c['--accent-text'],c['--accent'])>=4.5,(theme,'button contrast')
        assert ratio(c['--control-line'],c['--panel-subtle'])>=3,(theme,'control boundary',ratio(c['--control-line'],c['--panel-subtle']))
        for name in ('--mint','--amber','--danger'):
            assert ratio(c[name],c['--panel'])>=4.5,(theme,name)
        assert len({c['--map-walking'],c['--map-queued'],c['--map-serving']})==3
        assert c['--map-walking']==c['--map-route']
        for name in ('--map-walking','--map-queued','--map-serving'):
            assert ratio(c[name],c['--map-ground'])>=3,(theme,name)
        assert page.evaluate("localStorage.getItem('campusflow-theme')")==theme
        # React's canvas is repainted on appearance changes independently of the trace.
        page.wait_for_timeout(100)
        paint.add(hashlib.sha256(canvas.evaluate('(c)=>c.toDataURL()').encode()).hexdigest())
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),theme
    assert len(colors)==12 and len(paint)==12,(len(colors),len(paint))
    print('All 12 palettes, distinct canvas renders and key color contrasts passed; minimum text ratio:',round(minimum,2),flush=True)
    page.reload()
    expect(page.locator('html')).to_have_attribute('data-theme','sage')
    expect(canvas).to_be_visible(timeout=30000)
    screenshot(page,'simulation-sage')
    # Explicit legacy links and the new deep links.
    page.goto(URL+'/#services/requests')
    expect(page.get_by_role('heading',name='New student request',exact=False)).to_be_visible(timeout=30000)
    page.get_by_role('textbox',name='Problem or request').fill('I lost my student ID card and need a replacement.')
    req=page.locator('#service-tab-requests')
    req.focus()
    page.keyboard.press('ArrowRight')
    plan=page.locator('#service-tab-planner')
    expect(plan).to_be_focused()
    expect(req).to_have_attribute('aria-selected','true')
    page.keyboard.press('Enter')
    expect(plan).to_have_attribute('aria-selected','true')
    expect(page).to_have_url(URL+'/#services/planner')
    expect(page.get_by_role('heading',name='Build a semester plan',exact=False)).to_be_visible()
    page.go_back()
    expect(req).to_have_attribute('aria-selected','true')
    expect(page.get_by_role('textbox',name='Problem or request')).to_have_value('I lost my student ID card and need a replacement.')
    page.go_forward()
    expect(plan).to_have_attribute('aria-selected','true')
    group('Knowledge');tool('service','knowledge')
    expect(page.get_by_role('heading',name='Campus knowledge graph',exact=False)).to_be_visible()
    group('Student')
    expect(plan).to_have_attribute('aria-selected','true')
    tool('service','requests')
    # Contextual help keeps its previous focus and opens without switching tabs.
    help_button=page.locator('.tool-context-help:visible .help-trigger')
    help_button.click();expect(page.locator('.help-dialog')).to_be_visible()
    page.keyboard.press('Escape');expect(help_button).to_be_focused()
    page.get_by_role('button',name='Analyze request').click()
    memory=page.locator('details.working-memory:visible')
    expect(memory).to_be_visible(timeout=60000)
    page.get_by_role('button',name='Helpful',exact=True).click()
    expect(page.get_by_text('Feedback saved locally')).to_be_visible()
    screenshot(page,'student-sage')
    group('Staff');expect(page.get_by_role('heading',name='Review queue',exact=False)).to_be_visible(timeout=30000)
    group('Knowledge');tool('service','policy')
    expect(page.get_by_role('heading',name='Ask a policy question',exact=False)).to_be_visible()
    mode('Experiments');group('Operations');tool('experiment','validate')
    expect(page.get_by_role('heading',name='Observation dataset',exact=False)).to_be_visible()
    screenshot(page,'experiments-sage')
    page.get_by_role('button',name='Bundled demonstration').click()
    expect(page.get_by_text('30 days checked')).to_be_visible(timeout=30000)
    page.get_by_role('button',name='Fit and validate').click()
    expect(page.get_by_role('heading',name='Held-out day comparison',exact=False)).to_be_visible(timeout=90000)
    page.get_by_role('button',name='Use in counter planner').click()
    expect(page.get_by_text('Fitted assumptions and selected-day settings loaded into the planner.')).to_be_visible()
    expect(page.locator('#experiment-tab-allocate')).to_have_attribute('aria-selected','true')
    group('Evaluation');tool('experiment','agents')
    mem=page.locator('.memory-overview:visible');mem.locator('summary').click()
    expect(mem.get_by_role('row').filter(has_text='id replacement')).to_be_visible(timeout=30000)
    tool('experiment','retrieval')
    expect(page.get_by_role('heading',name='Retrieval evaluation',exact=False)).to_be_visible()
    page.get_by_role('button',name='Run retrieval comparison').click()
    expect(page.get_by_role('heading',name='Hybrid fusion',exact=True)).to_be_visible(timeout=60000)
    for area,items in [('Campus services',[('Student','requests'),('Student','planner'),('Staff','staff'),('Knowledge','policy'),('Knowledge','knowledge')]),('Experiments',[('Strategies','comparison'),('Strategies','advisor'),('Strategies','learning'),('Operations','allocate'),('Operations','validate'),('Operations','sensitivity'),('Operations','calibration'),('Evaluation','agents'),('Evaluation','retrieval')]),('Simulation',[])]:
        mode(area)
        for g,v in items or [(None,None)]:
            if g:group(g);tool('service' if area=='Campus services' else 'experiment',v)
            for w in [320,390,768,1000,1440]:
                page.set_viewport_size({'width':w,'height':900});page.wait_for_timeout(60)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(area,g,v,w,page.evaluate('document.documentElement.scrollWidth'))
            print('responsive',area,v,flush=True)
    page.set_viewport_size({'width':390,'height':850})
    mode('Campus services');group('Student');tool('service','planner')
    screenshot(page,'mobile-student')
    appearance('ocean')
    page.get_by_role('button',name='Change theme, current',exact=False).click()
    screenshot(page,'mobile-theme-picker')
    page.keyboard.press('Escape')
    expect(page.locator('.theme-dialog')).not_to_be_visible()
    page.goto(URL+'/#operations')
    expect(page.locator('#experiment-tab-allocate')).to_have_attribute('aria-selected','true')
    page.goto(URL+'/#retrieval')
    expect(page.locator('#experiment-tab-retrieval')).to_have_attribute('aria-selected','true')
    # Old theme values must be migrated cleanly and an unknown value reset.
    for old,new in [('dark','evergreen'),('light','sage'),('not-a-theme','evergreen')]:
        page.evaluate('(v)=>localStorage.setItem("campusflow-theme",v)',old);page.reload()
        expect(page.locator('html')).to_have_attribute('data-theme',new)
    assert not errors,errors
    print('Browser UI tests passed',flush=True)
    browser.close()
