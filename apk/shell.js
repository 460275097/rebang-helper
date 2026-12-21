/* ============================================================================
 * 热榜助手 · 安卓壳注入脚本（V7.9.1）
 * 只在 APK 的 WebView 里注入，网页版 / 电脑端一行都不改。
 *
 *  1. 顶栏精简：总览看板 / 列表 两个按钮只留图标；搜索框收成放大镜
 *  2. 朗读 / 刷新 / 翻译 / 设置 全部挪到屏幕右下贴边悬浮条
 *  3. 头条式横向 Tab：看板模式 = 分类频道（含广告推广位）；列表模式 = 有效新闻源
 *     支持点击切换、内容区左右滑动联动、下划线跟手、频道管理（增删排序隐藏）、状态记忆
 *  4. 列表更紧凑：单行标题、隐藏热度、隐藏收藏/转发（长按标题才弹出）
 *  5. 内置英汉词库：离线直译（随包，无需下载）；在线模型可用时优先，失败自动回落
 *  6. 中文题目只显示一遍（去掉重复的灰色译文行）
 * ========================================================================== */
(function () {
  if (window.__rbShell) { try { window.dispatchEvent(new Event('rb:reinject')); } catch (e) {} return; }
  window.__rbShell = 1;

  var N = window.RebangNative || {};
  var origFetch = window.fetch ? window.fetch.bind(window) : null;

  /* ======================================================= 0. 基础工具 == */
  function q(s, r) { try { return (r || document).querySelector(s); } catch (e) { return null; } }
  function qa(s, r) { try { return Array.prototype.slice.call((r || document).querySelectorAll(s)); } catch (e) { return []; } }
  function S() { try { return state; } catch (e) { return null; } }          /* 页面全局 state */
  function ls(k, d) { try { var v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function bind(el, key, ev, fn, cap) {
    if (!el) return;
    var k = '__b_' + key;
    if (el[k]) return;
    el[k] = 1;
    el.addEventListener(ev, fn, !!cap);
  }
  function toast(msg) {
    try { if (window.toast) { window.toast(msg); return; } } catch (e) {}
    try { N.toast && N.toast(msg); } catch (e) {}
  }
  function mk(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (m) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
    });
  }
  function isLatinTitle(t) {
    t = (t || '').trim();
    if (!/[A-Za-z]{3}/.test(t)) return false;
    var cjk = (t.match(/[\u3400-\u9fff\uf900-\ufaff]/g) || []).length;
    return cjk === 0 || (cjk / t.length) < 0.15;
  }

  /* ====================================================== 1. 内置词库 ==
   * 随 APK 打包，离线可用。词条按「新闻 / 财经 / 科技 / 体育 / 娱乐 / 社会」常用词整理，
   * 词条格式 word=中文，多词短语用空格分隔（优先最长匹配）。
   * ==================================================================== */
  var DICT_RAW =
    "the=|a=|an=|of=的|to=|in=在|on=在|for=为|with=与|and=和|or=或|but=但|as=作为|at=在|by=由|from=来自|" +
    "is=是|are=是|was=曾|were=曾|be=是|been=已|being=正在|will=将|would=将|can=能|could=可能|may=可能|might=可能|" +
    "should=应|must=必须|has=有|have=有|had=有|do=做|does=做|did=做|not=不|no=不|more=更多|most=最|less=更少|" +
    "than=比|this=这|that=那|these=这些|those=那些|it=它|its=其|they=他们|their=他们的|he=他|she=她|we=我们|" +
    "you=你|i=我|his=他的|her=她的|our=我们的|your=你的|my=我的|who=谁|what=什么|when=当|where=哪里|why=为什么|" +
    "how=如何|which=哪个|while=同时|after=之后|before=之前|during=期间|over=超过|under=在…下|between=之间|" +
    "among=之中|about=关于|into=进入|through=通过|against=反对|without=没有|within=在…内|up=上升|down=下降|" +
    "out=出|off=关闭|back=回|again=再次|now=现在|then=然后|just=刚|only=仅|also=也|still=仍|even=甚至|very=非常|" +
    "so=因此|such=这样的|both=两者|each=每个|every=每个|all=全部|any=任何|some=一些|many=许多|much=许多|" +
    "few=少数|other=其他|another=另一个|same=相同|new=新|old=旧|first=第一|last=最后|next=下一个|" +
    "here=这里|there=那里|today=今天|yesterday=昨天|tomorrow=明天|week=周|month=月|year=年|years=年|day=天|" +
    "time=时间|times=次|hour=小时|minute=分钟|morning=上午|night=夜间|" +
    "news=新闻|report=报道|reports=报道|reported=报道|study=研究|studies=研究|research=研究|survey=调查|" +
    "data=数据|analysis=分析|evidence=证据|result=结果|results=结果|researchers=研究人员|scientists=科学家|" +
    "experts=专家|expert=专家|professor=教授|university=大学|journal=期刊|paper=论文|published=发表|" +
    "according=根据|findings=发现|suggests=表明|shows=显示|show=显示|found=发现|says=表示|said=说|told=告诉|" +
    "warns=警告|warn=警告|claim=声称|claims=声称|likely=可能|reportedly=据报道|" +
    "increase=增加|increased=增加|decrease=下降|decline=下降|rise=上升|rose=上升|fall=下跌|fell=下跌|" +
    "growth=增长|grew=增长|rate=率|rates=率|percent=百分比|million=百万|billion=十亿|trillion=万亿|" +
    "people=人们|person=人|children=儿童|kids=孩子|women=女性|men=男性|students=学生|workers=工人|family=家庭|" +
    "government=政府|president=总统|minister=部长|ministry=部|official=官员|officials=官员|policy=政策|" +
    "policies=政策|law=法律|bill=法案|court=法院|judge=法官|election=选举|vote=投票|party=党|parliament=议会|" +
    "congress=国会|senate=参议院|military=军方|army=军队|war=战争|peace=和平|security=安全|defense=国防|" +
    "sanctions=制裁|treaty=条约|summit=峰会|talks=会谈|agreement=协议|deal=协议|trade=贸易|tariff=关税|" +
    "import=进口|imports=进口|export=出口|exports=出口|economy=经济|economic=经济的|market=市场|markets=市场|" +
    "stock=股票|stocks=股票|shares=股票|investor=投资者|investors=投资者|bank=银行|banks=银行|inflation=通胀|" +
    "interest=利息|currency=货币|dollar=美元|yuan=人民币|oil=石油|gas=天然气|energy=能源|price=价格|prices=价格|" +
    "cost=成本|costs=成本|budget=预算|debt=债务|tax=税|taxes=税|jobs=就业|job=工作|unemployment=失业|" +
    "employment=就业|wages=工资|salary=工资|company=公司|companies=公司|firm=公司|business=商业|industry=行业|" +
    "sector=行业|factory=工厂|production=生产|supply=供应|demand=需求|chain=链|sales=销售|profit=利润|" +
    "revenue=收入|investment=投资|technology=技术|tech=科技|digital=数字|internet=互联网|online=在线|" +
    "software=软件|hardware=硬件|chip=芯片|chips=芯片|chipmakers=芯片厂商|computer=计算机|phone=手机|" +
    "mobile=移动|network=网络|cloud=云|platform=平台|device=设备|devices=设备|screen=屏幕|battery=电池|" +
    "artificial=人工|intelligence=智能|artificial intelligence=人工智能|machine learning=机器学习|" +
    "model=模型|models=模型|algorithm=算法|algorithms=算法|robot=机器人|robots=机器人|automation=自动化|" +
    "generative=生成式|chatbot=聊天机器人|data center=数据中心|openai=OpenAI|google=谷歌|microsoft=微软|" +
    "apple=苹果|amazon=亚马逊|meta=Meta|tesla=特斯拉|nvidia=英伟达|samsung=三星|huawei=华为|" +
    "bytedance=字节跳动|alibaba=阿里巴巴|tencent=腾讯|baidu=百度|xiaomi=小米|intel=英特尔|nasa=美国航天局|" +
    "climate=气候|climate change=气候变化|warming=变暖|carbon=碳|emissions=排放|environment=环境|" +
    "pollution=污染|water=水|air=空气|temperature=温度|heat=高温|weather=天气|storm=风暴|flood=洪水|" +
    "drought=干旱|earthquake=地震|virus=病毒|disease=疾病|health=健康|hospital=医院|vaccine=疫苗|cancer=癌症|" +
    "drug=药物|mental=心理|brain=大脑|sleep=睡眠|diet=饮食|obesity=肥胖|exercise=运动|food=食品|sugar=糖|" +
    "school=学校|education=教育|teacher=教师|exam=考试|housing=住房|home=家|city=城市|cities=城市|" +
    "country=国家|countries=国家|region=地区|world=世界|global=全球|international=国际|national=国家|" +
    "local=本地|public=公共|community=社区|social=社会|media=媒体|facebook=脸书|twitter=推特|youtube=优兔|" +
    "tiktok=抖音|wechat=微信|sport=体育|sports=体育|football=足球|soccer=足球|basketball=篮球|tennis=网球|" +
    "olympic=奥运|olympics=奥运会|match=比赛|game=比赛|team=球队|player=球员|coach=教练|league=联赛|" +
    "championship=锦标赛|medal=奖牌|win=获胜|wins=获胜|loss=失利|season=赛季|club=俱乐部|" +
    "film=电影|movie=电影|music=音乐|album=专辑|song=歌曲|artist=艺术家|singer=歌手|actor=演员|" +
    "actress=女演员|star=明星|show=节目|series=剧集|netflix=奈飞|hollywood=好莱坞|box office=票房|" +
    "director=导演|award=奖项|concert=演唱会|gaming=游戏|video=视频|streaming=流媒体|" +
    "top=最高|best=最佳|biggest=最大|largest=最大|high=高|low=低|long=长|short=短|big=大|small=小|" +
    "major=主要|minor=次要|key=关键|main=主要|important=重要|possible=可能|available=可用|record=纪录|" +
    "level=水平|number=数量|total=总计|average=平均|half=一半|part=部分|group=集团|center=中心|plan=计划|" +
    "plans=计划|project=项目|program=项目|system=系统|service=服务|services=服务|product=产品|products=产品|" +
    "users=用户|user=用户|customer=客户|customers=客户|market share=市场份额|launch=推出|launched=推出|" +
    "release=发布|released=发布|update=更新|updated=更新|version=版本|feature=功能|features=功能|app=应用|" +
    "apps=应用|review=评测|test=测试|tests=测试|tool=工具|tools=工具|support=支持|issue=问题|issues=问题|" +
    "problem=问题|problems=问题|risk=风险|risks=风险|crisis=危机|change=变化|changes=变化|impact=影响|" +
    "effect=影响|effects=影响|cause=原因|reason=原因|reasons=原因|future=未来|past=过去|history=历史|" +
    "attack=袭击|attacks=袭击|killed=死亡|dead=死亡|injured=受伤|police=警方|crime=犯罪|murder=谋杀|" +
    "arrest=逮捕|arrested=被捕|suspect=嫌疑人|investigation=调查|trial=审判|prison=监狱|protest=抗议|" +
    "protests=抗议|strike=罢工|union=工会|disaster=灾难|accident=事故|rescue=救援|aid=援助|refugee=难民|" +
    "refugees=难民|border=边境|immigration=移民|migrant=移民|visa=签证|travel=旅行|tourism=旅游|" +
    "airline=航空|flight=航班|airport=机场|train=火车|railway=铁路|road=道路|traffic=交通|car=汽车|" +
    "cars=汽车|vehicle=车辆|electric=电动|charging=充电|driver=司机|safety=安全|recall=召回|fire=火灾|" +
    "explosion=爆炸|building=建筑|bridge=桥梁|construction=建设|rent=租金|mortgage=房贷|loan=贷款|" +
    "credit=信用|insurance=保险|pension=养老金|retirement=退休|savings=储蓄|wealth=财富|rich=富裕|" +
    "poor=贫困|poverty=贫困|inequality=不平等|income=收入|shopping=购物|retail=零售|consumer=消费者|" +
    "consumers=消费者|brand=品牌|ad=广告|ads=广告|advertising=广告|marketing=营销|campaign=活动|" +
    "discount=折扣|sale=促销|free=免费|paid=付费|subscription=订阅|fee=费用|fees=费用|" +
    "weekend=周末|holiday=假期|festival=节日|weather forecast=天气预报|war crime=战争罪|" +
    "prime minister=总理|foreign minister=外长|white house=白宫|european union=欧盟|united states=美国|" +
    "united nations=联合国|south china sea=南海|taiwan=台湾|hong kong=中国香港|macao=中国澳门|" +
    "beijing=北京|shanghai=上海|shenzhen=深圳|guangzhou=广州|china=中国|chinese=中国的|" +
    "japan=日本|korea=韩国|india=印度|russia=俄罗斯|ukraine=乌克兰|europe=欧洲|africa=非洲|" +
    "middle east=中东|israel=以色列|iran=伊朗|gaza=加沙|trump=特朗普|biden=拜登|putin=普京|" +
    "xi jinping=习近平|modi=莫迪|musk=马斯克|altman=奥尔特曼|zuckerberg=扎克伯格|" +
    "employment rate=就业率|interest rate=利率|central bank=央行|stock market=股市|" +
    "supply chain=供应链|semiconductor=半导体|electric vehicle=电动汽车|renewable energy=可再生能源|" +
    "public health=公共卫生|health care=医疗|social media=社交媒体|climate summit=气候峰会|" +
    /* —— 常见动词 / 形容词 / 新闻高频词（补充，提升离线直译可读性）—— */
    "race=争夺|races=争夺|racing=争夺|expand=扩大|expands=扩大|expanded=扩大|expanding=扩大|expansion=扩张|" +
    "advanced=先进|packaging=封装|capacity=产能|boost=提振|boosts=提振|boosted=提振|surge=激增|surged=激增|" +
    "soar=飙升|soared=飙升|plunge=暴跌|plunged=暴跌|slump=下滑|slumped=下滑|jump=跳升|jumped=跳升|" +
    "announce=宣布|announced=宣布|unveil=发布|unveiled=发布|launching=推出|cut=削减|cuts=削减|cutting=削减|" +
    "raise=提高|raises=提高|raised=提高|hit=冲击|hits=冲击|face=面临|faces=面临|facing=面临|seek=寻求|seeks=寻求|" +
    "urge=敦促|urges=敦促|urged=敦促|block=阻止|blocks=阻止|blocked=阻止|ban=禁止|bans=禁止|banned=禁止|" +
    "allow=允许|allows=允许|allowed=允许|approve=批准|approved=批准|reject=否决|rejected=否决|" +
    "sign=签署|signed=签署|pass=通过|passed=通过|delay=推迟|delayed=推迟|resume=恢复|halt=暂停|halted=暂停|" +
    "buy=购买|bought=购买|sell=出售|sold=出售|merge=合并|acquire=收购|acquired=收购|invest=投资|invested=投资|" +
    "spend=支出|spending=支出|earn=盈利|earned=盈利|lose=失去|lost=失去|beat=击败|beats=击败|lead=领先|leads=领先|" +
    "join=加入|joins=加入|leave=离开|leaves=离开|quit=辞职|resign=辞职|resigned=辞职|step down=卸任|" +
    "appoint=任命|appointed=任命|nominate=提名|elect=选举|elected=当选|accuse=指责|accused=被控|charge=指控|" +
    "charged=被控|sue=起诉|sued=起诉|fine=罚款|fined=罚款|jail=监禁|sentence=判刑|sentenced=判刑|" +
    "investigate=调查|probe=调查|raid=突击搜查|seize=查获|rescue=营救|evacuate=疏散|deploy=部署|" +
    "strike=袭击|struck=袭击|target=目标|targeted=针对|damage=破坏|destroy=摧毁|destroyed=摧毁|" +
    "rebuild=重建|recover=复苏|recovered=复苏|improve=改善|improved=改善|worsen=恶化|remain=仍然|remains=仍然|" +
    "continue=继续|continues=继续|expect=预计|expected=预计|prepare=准备|consider=考虑|decide=决定|" +
    "decided=决定|agree=同意|agreed=同意|refuse=拒绝|refused=拒绝|deny=否认|denied=否认|admit=承认|" +
    "confirmed=确认|reveal=披露|revealed=披露|warned=警告|urged=敦促|pledge=承诺|vow=誓言|" +
    "global=全球|national=全国|regional=区域|federal=联邦|official=官方|former=前|current=现任|senior=高级|" +
    "record=创纪录|sharp=大幅|slight=小幅|steady=平稳|strong=强劲|weak=疲弱|robust=稳健|sluggish=低迷|" +
    "growing=日益增长|rising=上升|falling=下降|mounting=不断上升|ongoing=持续|upcoming=即将|planned=计划中|" +
    "proposed=拟议|potential=潜在|unlikely=不太可能|unprecedented=前所未有|controversial=有争议|" +
    "illegal=非法|legal=合法|deadly=致命|fatal=致命|severe=严重|massive=大规模|rapid=快速|slow=缓慢|" +
    "early=早期|late=后期|monthly=月度|annual=年度|quarterly=季度|daily=每日|weekly=每周|" +
    "remote=远程|hybrid=混合|smart=智能|green=绿色|clean=清洁|renewable=可再生|nuclear=核|" +
    "industrial=工业|commercial=商业|financial=金融|political=政治|medical=医疗|scientific=科学|" +
    "technical=技术|social=社会|cultural=文化|traditional=传统|modern=现代|popular=受欢迎|famous=著名|" +
    "leading=领先的|fastest=最快|best-selling=畅销|high-tech=高科技|low-cost=低成本|" +
    "quarter=季度|decade=十年|startup=初创公司|startups=初创公司|giant=巨头|giants=巨头|rival=竞争对手|" +
    "rivals=竞争对手|partner=合作伙伴|partnership=合作|merger=合并|acquisition=收购|contract=合同|" +
    "order=订单|orders=订单|shortage=短缺|surplus=盈余|inventory=库存|shipment=出货|shipments=出货|" +
    "plant=工厂|facility=设施|output=产量|slowdown=放缓|recession=衰退|recovery=复苏|stimulus=刺激|" +
    "subsidy=补贴|subsidies=补贴|restrictions=限制|regulation=监管|regulators=监管机构|compliance=合规|" +
    "antitrust=反垄断|lawsuit=诉讼|ruling=裁决|verdict=裁决|appeal=上诉|legislation=立法|lawmakers=议员|" +
    "cabinet=内阁|coalition=联盟|opposition=反对派|referendum=公投|poll=民调|polls=民调|turnout=投票率|" +
    "majority=多数|minority=少数|diplomat=外交官|diplomacy=外交|embassy=大使馆|delegation=代表团|" +
    "spokesperson=发言人|smartphone=智能手机|laptop=笔记本电脑|tablet=平板|wearable=可穿戴|" +
    "virtual reality=虚拟现实|augmented reality=增强现实|metaverse=元宇宙|blockchain=区块链|" +
    "cryptocurrency=加密货币|bitcoin=比特币|ethereum=以太坊|token=代币|mining=挖矿|quantum=量子|" +
    "supercomputer=超级计算机|satellite=卫星|rocket=火箭|spacecraft=航天器|orbit=轨道|rover=探测器|" +
    "telescope=望远镜|genome=基因组|gene=基因|protein=蛋白质|cell=细胞|immune=免疫|antibody=抗体|" +
    "clinical trial=临床试验|patients=患者|patient=患者|symptoms=症状|infection=感染|outbreak=疫情|" +
    "pandemic=大流行|epidemic=流行病|variant=变异株|mutation=突变|lockdown=封控|quarantine=隔离|" +
    "coal=煤炭|solar=太阳能|wind=风能|hydropower=水电|reactor=反应堆|grid=电网|pipeline=管道|" +
    "crude=原油|barrel=桶|refinery=炼油厂|net zero=净零|fossil fuel=化石燃料|sustainability=可持续|" +
    "biodiversity=生物多样性|ecosystem=生态系统|deforestation=森林砍伐|wildfire=野火|hurricane=飓风|" +
    "typhoon=台风|glacier=冰川|sea level=海平面|famine=饥荒|tournament=锦标赛|qualifier=预选赛|" +
    "semifinal=半决赛|final=决赛|fixture=赛程|transfer=转会|injury=伤病|suspension=禁赛|doping=兴奋剂|" +
    "podium=领奖台|premiere=首映|sequel=续集|franchise=系列|ratings=收视率|viewer=观众|" +
    "audience=受众|subscriber=订阅者|subscribers=订阅者|ahead=提前|amid=在…之际|despite=尽管|" +
    "however=然而|because=因为|since=自|until=直到|toward=朝向|across=横跨|around=约|nearly=近|" +
    "almost=几乎|especially=尤其|including=包括|such as=例如|as well as=以及|according to=根据|" +
    "in order to=为了|due to=由于|instead of=而不是|rather than=而不是|more than=超过|less than=少于|" +
    "at least=至少|up to=多达|about to=即将|so far=迄今|once=一旦|twice=两次|again=再次|together=一起|" +
    "alone=单独|instead=反而|meanwhile=与此同时|otherwise=否则|therefore=因此|perhaps=或许|" +
    "reportedly=据报道|allegedly=据称|unexpectedly=意外地|officially=正式|publicly=公开|" +
    "fed=美联储|reshape=重塑|find=发现|finds=发现|seek to=试图|aims to=旨在|set to=即将|due=到期|" +
    "higher=更高|lower=更低|twice as=两倍|one-third=三分之一|two-thirds=三分之二|half of=一半|";

  var DICT = {}, DMAX = 1;
  (function () {
    var arr = DICT_RAW.split('|');
    for (var i = 0; i < arr.length; i++) {
      var p = arr[i].indexOf('=');
      if (p < 1) continue;
      var k = arr[i].slice(0, p).toLowerCase().trim();
      var v = arr[i].slice(p + 1);
      if (!k) continue;
      DICT[k] = v;
      var w = k.split(' ').length;
      if (w > DMAX) DMAX = w;
    }
  })();

  var PUNC = {
    ',': '，', '.': '。', '?': '？', '!': '！', ':': '：', ';': '；',
    '(': '（', ')': '）', '"': '“', "'": '’', '、': '、', '，': '，', '。': '。',
    '！': '！', '？': '？', '：': '：', '；': '；', '（': '（', '）': '）',
    '“': '“', '”': '”', '-': '-', '/': '/', '&': '和'
  };

  function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }

  /* 单词查询：没收录时按常见词尾变形回推（-s/-es/-ed/-ing/-ies） */
  function dictLookup(w) {
    if (has(DICT, w)) return DICT[w];
    var cands = [];
    if (/ies$/.test(w)) cands.push(w.slice(0, -3) + 'y');
    if (/ied$/.test(w)) cands.push(w.slice(0, -3) + 'y');
    if (/es$/.test(w)) cands.push(w.slice(0, -2));
    if (/s$/.test(w)) cands.push(w.slice(0, -1));
    if (/ed$/.test(w)) { cands.push(w.slice(0, -2)); cands.push(w.slice(0, -1)); }
    if (/ing$/.test(w)) { cands.push(w.slice(0, -3)); cands.push(w.slice(0, -3) + 'e'); }
    for (var i = 0; i < cands.length; i++) if (has(DICT, cands[i])) return DICT[cands[i]];
    return null;
  }

  /* 词库直译：最长短语优先，专有名词原样保留 */
  function dictTranslate(text) {
    var toks = String(text || '').match(/[A-Za-z][A-Za-z0-9'\-.&]*|\d+(?:[.,]\d+)*%?|[，。！？、；：,.!?;:()（）“”"']/g) || [];
    var out = '', i = 0, guard = 0;
    while (i < toks.length && guard++ < 4000) {
      var t = toks[i];
      if (/^[A-Za-z]/.test(t)) {
        var hit = false;
        var maxN = Math.min(DMAX, 5);
        for (var n = maxN; n >= 1; n--) {
          if (i + n > toks.length) continue;
          var ws = [], ok = true;
          for (var k = 0; k < n; k++) {
            var tk = toks[i + k];
            if (!/^[A-Za-z]/.test(tk || '')) { ok = false; break; }
            ws.push(tk.toLowerCase());
          }
          if (!ok) continue;
          var key = ws.join(' ');
          if (has(DICT, key)) {
            out += DICT[key];
            i += n;
            hit = true;
            break;
          }
        }
        if (hit) continue;
        var low = t.toLowerCase().replace(/\.$/, '');
        var dv = dictLookup(low);
        if (dv !== null) { out += dv; i++; continue; }
        out += (out && /[A-Za-z0-9]$/.test(out) ? ' ' : '') + t;
        i++; continue;
      }
      if (/^\d/.test(t)) {
        out += (out && /[A-Za-z0-9]$/.test(out) ? ' ' : '') + t;
        i++; continue;
      }
      out += PUNC[t] || '';
      i++;
    }
    return out.replace(/\s{2,}/g, ' ').replace(/\s+([，。！？、；：）】」])/g, '$1').trim();
  }

  window.__rbDictTr = dictTranslate;      /* 便于自测 */

  /* ============================================ 2. ML Kit（可用时优先）== */
  var mlState = 'idle', mlMsg = '', mlSeq = 0, mlCbs = {};
  window.__mlTrans = function (id, arrJson) {
    var cb = mlCbs[id]; if (!cb) return;
    delete mlCbs[id];
    var arr = []; try { arr = JSON.parse(arrJson || '[]'); } catch (e) {}
    cb(arr);
  };
  window.__mlStatus = function (st, msg) {
    mlState = st || 'idle';
    mlMsg = msg || '';
    if (st === 'error' || st === 'unavailable') mlState = st;
    try { refreshOffBox(); } catch (e) {}
    try {
      if (st === 'ready') toast('离线翻译模型已就绪，英文标题可离线翻译了');
      /* V8.2.6：unavailable/error 不再弹「下载失败」恐吓——翻译本来就能用（在线+内置词库） */
      else if (st === 'unavailable') toast('本机无 Google 服务，端侧模型不可下载；翻译已用在线+内置词库');
    } catch (e) {}
  };
  try {
    var mj = JSON.parse((N.mlStatus && N.mlStatus()) || '{}');
    if (mj && mj.ready) mlState = 'ready';
  } catch (e) {}

  function mlBatch(texts) {
    return new Promise(function (resolve, reject) {
      if (mlState !== 'ready' || !N.mlTranslate) { reject(new Error('ml-not-ready')); return; }
      var id = 'm' + (++mlSeq), done = false;
      var tm = setTimeout(function () { if (done) return; done = true; delete mlCbs[id]; reject(new Error('timeout')); }, 20000);
      mlCbs[id] = function (arr) { if (done) return; done = true; clearTimeout(tm); resolve(arr || []); };
      try { N.mlTranslate(id, JSON.stringify(texts)); }
      catch (e) { done = true; clearTimeout(tm); delete mlCbs[id]; reject(e); }
    });
  }

  function jsonResp(obj) {
    try {
      return Promise.resolve(new Response(JSON.stringify(obj), {
        status: 200, headers: { 'Content-Type': 'application/json' }
      }));
    } catch (e) { return null; }
  }

  /* 在线翻译 → 缺的用词库补，保证「每条都有中文」 */
  function fillByDict(map, texts) {
    (texts || []).forEach(function (t) {
      if (map[t]) return;
      var z = dictTranslate(t);
      if (z && /[\u4e00-\u9fff]/.test(z) && z !== t) map[t] = z;
    });
    return map;
  }

  function onlineTranslate(texts, init) {
    if (!origFetch) return jsonResp({ map: fillByDict({}, texts), engine: 'builtin', ok: true });
    return origFetch('/api/translate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ texts: texts, engine: 'auto' })
    }).then(function (r) { return r.json(); }).then(function (j) {
      var map = (j && j.map) || {};
      return jsonResp({ map: fillByDict(map, texts), engine: (j && j.engine) || 'online', ok: true });
    }).catch(function () {
      return jsonResp({ map: fillByDict({}, texts), engine: 'builtin', ok: true });
    });
  }

  function translateSmart(texts) {
    if (mlState !== 'ready') return onlineTranslate(texts);
    return mlBatch(texts).then(function (arr) {
      var map = {}, miss = [];
      texts.forEach(function (t, i) {
        var z = String((arr && arr[i]) || '').trim();
        if (z && z !== t) map[t] = z; else miss.push(t);
      });
      if (!miss.length) return jsonResp({ map: map, engine: 'mlkit', ok: true });
      return onlineTranslate(miss).then(function (r) { return r.json(); }).then(function (j) {
        var m2 = (j && j.map) || {};
        Object.keys(m2).forEach(function (k) { if (m2[k]) map[k] = m2[k]; });
        return jsonResp({ map: map, engine: 'mlkit+online', ok: true });
      });
    }).catch(function () { return onlineTranslate(texts); });
  }

  /* =============================================== 3. fetch 接管 == */
  function offlineStatus() {
    var size = DICT_RAW.length * 2;
    var ml = mlState === 'ready';
    var st = ml ? 'ready' : (mlState === 'downloading' ? 'downloading' : (mlState === 'error' ? 'error' : 'idle'));
    return {
      ok: true,
      status: {
        state: st,
        installed: ml,
        size: ml ? 35 * 1024 * 1024 : 0,
        engine: ml ? 'Google ML Kit 英→中（端侧离线）' : '内置英汉词库（在线翻译优先）',
        runtime: true,
        msg: ml ? '模型已就绪' : (mlState === 'downloading' ? '正在下载模型…' : '翻译已就绪（在线翻译 + 内置词库）'),
        pct: ml ? 100 : 0,
        got: ml ? 35 * 1024 * 1024 : 0,
        total: 35 * 1024 * 1024
      }
    };
  }

  if (origFetch) {
    window.fetch = function (input, init) {
      var url = (typeof input === 'string') ? input : ((input && input.url) || '');
      var method = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();

      if (url.indexOf('/api/translate') >= 0 && method === 'POST' && init && init.body) {
        var body = null;
        try { body = JSON.parse(init.body); } catch (e) {}
        var texts = body && body.texts;
        if (texts && texts.length && (body.engine || 'auto') === 'auto') {
          return translateSmart(texts).then(function (r) { return r; });
        }
        return origFetch(input, init);
      }
      if (url.indexOf('/api/offline/status') >= 0) {
        var r0 = jsonResp(offlineStatus()); if (r0) return r0;
      }
      if (url.indexOf('/api/offline/download') >= 0) {
        try { N.mlPrewarm && N.mlPrewarm(); } catch (e) {}
        mlState = 'downloading';
        var r1 = jsonResp(offlineStatus()); if (r1) return r1;
      }
      if (url.indexOf('/api/offline/delete') >= 0) {
        try { N.mlDelete && N.mlDelete(); } catch (e) {}
        mlState = 'idle';
        var r2 = jsonResp(offlineStatus()); if (r2) return r2;
      }
      return origFetch(input, init);
    };
  }

  /* =============================================== 4. 顶栏（图标化）== */
  var ICON = {
    board: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="3.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.6"/></svg>',
    list: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6.5h16"/><path d="M4 12h16"/><path d="M4 17.5h16"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16"/><path d="M4 12h16"/><path d="M4 17h16"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    star: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="m12 3.6 2.6 5.4 5.9.9-4.3 4.2 1 5.9-5.2-2.8-5.2 2.8 1-5.9L3.5 9.9l5.9-.9z"/></svg>',
    share: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12v7a1.5 1.5 0 0 0 1.5 1.5h13A1.5 1.5 0 0 0 20 19v-7"/><path d="M12 15.5V3.5"/><path d="m7.5 8 4.5-4.5L16.5 8"/></svg>',
    link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M10 13.5a3.5 3.5 0 0 0 5 0l3-3a3.5 3.5 0 0 0-5-5l-1 1"/><path d="M14 10.5a3.5 3.5 0 0 0-5 0l-3 3a3.5 3.5 0 0 0 5 5l1-1"/></svg>',
    open: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M14 4h6v6"/><path d="M20 4 10.5 13.5"/><path d="M18 14v5a1.5 1.5 0 0 1-1.5 1.5H5.5A1.5 1.5 0 0 1 4 19V8a1.5 1.5 0 0 1 1.5-1.5H10"/></svg>'
  };

  function buildTopbar() {
    var sb = q('#segLayout');
    if (sb && !sb.__rbIcon) {
      sb.__rbIcon = 1;
      var b1 = q('[data-v="board"]', sb), b2 = q('[data-v="list"]', sb);
      if (b1) { b1.innerHTML = ICON.board; b1.setAttribute('aria-label', '总览看板'); b1.setAttribute('title', '总览看板'); }
      if (b2) { b2.innerHTML = ICON.list; b2.setAttribute('aria-label', '列表'); b2.setAttribute('title', '列表'); }
    }
    var box = q('.search');
    if (box && !box.__rbMini) {
      box.__rbMini = 1;
      box.classList.add('rbMini');
      bind(box, 'mini', 'click', function (e) {
        if (box.classList.contains('rbOpen')) return;
        e.preventDefault();
        box.classList.add('rbOpen');
        var inp = q('#q', box);
        if (inp) setTimeout(function () { try { inp.focus(); } catch (er) {} }, 60);
      }, true);
      var inp = q('#q', box);
      if (inp) {
        bind(inp, 'blur', 'blur', function () {
          setTimeout(function () {
            if (!inp.value) box.classList.remove('rbOpen');
          }, 120);
        });
        bind(inp, 'esc', 'keydown', function (e) {
          if (e.key === 'Escape') { box.classList.remove('rbOpen'); inp.blur(); }
        });
      }
    }
    var fb = q('#btnFb');
    if (fb) fb.style.display = 'none';

    /* 点「总览看板」= 回到聚合（页面对单源视图也会画看板，容易卡在某个源里） */
    var seg = q('#segLayout');
    bind(seg, 'board', 'click', function (e) {
      var b = e.target.closest ? e.target.closest('button') : null;
      if (!b || b.getAttribute('data-v') !== 'board') return;
      setTimeout(function () {
        var s = S();
        if (s && s.view !== 'all') {
          s.view = 'all';
          try { window.renderSidebar && window.renderSidebar(); window.render && window.render(); } catch (er) {}
        }
      }, 0);
    }, true);
  }

  /* 右下贴边悬浮条：朗读 / 刷新 / 翻译 / 设置 */
  function buildRail() {
    var rail = q('#rbRail');
    if (!rail) {
      rail = mk('div', '', '');
      rail.id = 'rbRail';
      document.body.appendChild(rail);
    }
    /* 侧边栏按钮：和顶栏左上角那颗功能一样，放最前面，拇指够得着 */
    if (!q('#rbMenu2')) {
      var mb = mk('button', 'ri', '');
      mb.id = 'rbMenu2';
      mb.setAttribute('aria-label', '侧边栏');
      mb.innerHTML = ICON.more;
      mb.onclick = function (ev) { ev.stopPropagation(); toggleSide(); };
      rail.appendChild(mb);
    }
    ['btnTts', 'btnRefresh', 'btnTr', 'btnSet2'].forEach(function (id) {
      var b = q('#' + id);
      if (!b || b.parentNode === rail) return;
      b.classList.remove('ib');
      b.classList.add('ri');
      rail.appendChild(b);
    });
  }

  /* =========================================== 5. 横向 Tab 栏 == */
  var TB = { ad: false, boardSig: '', listSig: '', ind: null, host: null };

  function catsAll() {
    var s = S();
    var cs = (s && s.cfg && s.cfg.settings && s.cfg.settings.cats) || [];
    return Array.isArray(cs) ? cs : [];
  }

  function tabHost() {
    if (TB.host && TB.host.parentNode) return TB.host;
    var tb = q('.topbar'), content = q('#content');
    if (!tb || !content) return null;
    var host = q('#rbTabs');
    if (!host) {
      host = mk('div', '', '');
      host.id = 'rbTabs';
      tb.parentNode.insertBefore(host, content);
    }
    TB.host = host;
    return host;
  }

  function tabMode(s) {
    if (!s) return 'none';
    /* V8.1.4：AI 研究台是独立界面，顶部分类 tab 条整条隐藏（用户 11-28 指定） */
    if (s.view === 'lab') return 'none';
    if (s.view === 'fav' || s.view === 'hist') return 'none';
    if (s.layout === 'board' && s.cat !== '__top' && s.cat !== '__region') return 'board';
    return 'list';
  }

  function paintIndicator(host, animate) {
    var on = q('.tb.on', host);
    var ind = q('.tb-ind', host);
    if (!on || !ind) return;
    var x = on.offsetLeft + 12;
    var w = Math.max(18, on.offsetWidth - 24);
    ind.style.transition = animate ? 'transform .22s cubic-bezier(.2,.8,.3,1),width .22s ease' : 'none';
    ind.style.width = w + 'px';
    ind.style.transform = 'translateX(' + x + 'px)';
  }

  function scrollTabToCenter(host, tab, smooth) {
    if (!tab) return;
    var sc = q('.tb-scroll', host);
    if (!sc) return;
    var left = tab.offsetLeft - (sc.clientWidth - tab.offsetWidth) / 2;
    left = Math.max(0, Math.min(left, sc.scrollWidth - sc.clientWidth));
    if (smooth && sc.scrollTo) sc.scrollTo({ left: left, behavior: 'smooth' });
    else sc.scrollLeft = left;
  }

  function buildBoardTabs(host, s) {
    var cats = [];
    try { cats = (window.visibleCatsList ? window.visibleCatsList() : catsAll().slice(0)) || []; } catch (e) { cats = catsAll().slice(0); }
    if (!cats.length) cats = ['全部'];
    /* V7.9.3：「推广」是真实分类（推荐页），不再单开一个假 Tab */
    var sig = 'b|' + cats.join(',') + '|' + (s.cat || '');
    if (sig === TB.boardSig) {
      qa('.tb', host).forEach(function (b) {
        var id = b.getAttribute('data-c');
        b.classList.toggle('on', id === (s.cat || '全部'));
      });
      paintIndicator(host, true);
      var act = q('.tb.on', host); scrollTabToCenter(host, act, false);
      return;
    }
    TB.boardSig = sig;

    var html = '<div class="tb-scroll"><div class="tb-inner">';
    cats.forEach(function (c) {
      var on = c === (s.cat || '全部');
      html += '<button class="tb' + (on ? ' on' : '') + '" data-c="' + esc(c) + '">' + esc(c) + '</button>';
    });
    html += '<i class="tb-ind"></i></div></div>';
    html += '<button class="tb-more" id="rbTbMore" aria-label="频道管理">' + ICON.more + '</button>';
    host.innerHTML = html;

    bind(q('.tb-scroll', host), 'tbs', 'scroll', function () {
      host.classList.toggle('scrolled', q('.tb-scroll', host).scrollLeft > 2);
    });
    qa('.tb', host).forEach(function (b) {
      bind(b, 'tbc', 'click', function () { selectBoardTab(b.getAttribute('data-c')); });
    });
    bind(q('#rbTbMore', host), 'more', 'click', function (e) { e.stopPropagation(); openChannels(); });
    paintIndicator(host, false);
    scrollTabToCenter(host, q('.tb.on', host), false);
  }

  function buildListTabs(host, s) {
    var srcs = (s.cfg.sources || []).filter(function (x) {
      if (!x.enabled) return false;
      try { if (!window.inCat(x)) return false; } catch (e) {}
      var d = s.data[x.id] || {};
      return !d.error && d.items && d.items.length;
    });
    var sig = 'l|' + srcs.map(function (x) { return x.id + ':' + x.name + ':' + ((s.data[x.id] || {}).items || []).length; }).join(',') +
      '|' + (s.view || 'all');
    if (sig === TB.listSig) {
      qa('.tb', host).forEach(function (b) {
        b.classList.toggle('on', b.getAttribute('data-s') === (s.view || 'all'));
      });
      paintIndicator(host, true);
      scrollTabToCenter(host, q('.tb.on', host), false);
      return;
    }
    TB.listSig = sig;

    var html = '<div class="tb-scroll"><div class="tb-inner">';
    html += '<button class="tb' + ((s.view || 'all') === 'all' ? ' on' : '') + '" data-s="all">聚合</button>';
    srcs.forEach(function (x) {
      var n = ((s.data[x.id] || {}).items || []).length;
      html += '<button class="tb' + (s.view === x.id ? ' on' : '') + '" data-s="' + esc(x.id) + '">' +
        esc(x.name) + '<em>' + n + '</em></button>';
    });
    html += '<i class="tb-ind"></i></div></div>';
    host.innerHTML = html;

    qa('.tb', host).forEach(function (b) {
      bind(b, 'tbc', 'click', function () { selectListTab(b.getAttribute('data-s')); });
    });
    paintIndicator(host, false);
    scrollTabToCenter(host, q('.tb.on', host), false);
  }

  function renderTabs() {
    var s = S(), host = tabHost();
    if (!s || !host) return;
    var mode = tabMode(s);
    if (mode !== 'board') TB.ad = false;          /* 只有看板模式才有广告位 */
    if (mode === 'none') { host.style.display = 'none'; host.innerHTML = ''; TB.boardSig = TB.listSig = ''; return; }
    host.style.display = 'flex';
    host.classList.toggle('is-list', mode === 'list');
    if (mode === 'board') buildBoardTabs(host, s);
    else buildListTabs(host, s);
  }

  function boardSeq() {
    var cats = [];
    try { cats = (window.visibleCatsList ? window.visibleCatsList() : ['全部']) || ['全部']; } catch (e) { cats = ['全部']; }
    return cats;
  }

  function selectBoardTab(c) {
    var s = S(); if (!s) return;
    TB.ad = false;
    lsSet('rb_tab_cat', c);
    try {
      s.cat = c; s.view = 'all'; s.layout = 'board';
      window.renderCats && window.renderCats();
      window.renderSidebar && window.renderSidebar();
      window.render && window.render();
    } catch (e) {}
    renderTabs();
    var host = tabHost();
    if (host) scrollTabToCenter(host, q('.tb.on', host), true);
  }

  function selectListTab(id) {
    var s = S(); if (!s) return;
    lsSet('rb_tab_src', id || 'all');
    TB.ad = false;
    try {
      s.view = id; 
      window.renderSidebar && window.renderSidebar();
      window.render && window.render();
    } catch (e) {}
    renderTabs();
  }

  /* 内容区左右滑动 → 切换 Tab（首尾循环） */
  function stepTab(dir) {
    var s = S(); if (!s) return;
    var mode = tabMode(s);
    if (mode === 'board') {
      var seq = boardSeq();
      var cur = TB.ad ? '__ad__' : (s.cat || '全部');
      var i = seq.indexOf(cur);
      if (i < 0) i = 0;
      var n = (i + dir + seq.length) % seq.length;      /* 首尾无限循环 */
      selectBoardTab(seq[n]);
    } else if (mode === 'list') {
      var tabs = qa('#rbTabs .tb');
      if (!tabs.length) return;
      var ids = tabs.map(function (b) { return b.getAttribute('data-s'); });
      var k = ids.indexOf(s.view || 'all');
      if (k < 0) k = 0;
      var m = (k + dir + ids.length) % ids.length;
      selectListTab(ids[m]);
    }
  }

  /* V7.9.3：广告/推广页交给页面自己的「推广」分类渲染（文案与形式都可在设置里改） */
  function paintAd() {
    var s = S(); if (!s) return;
    try { s.cat = '推广'; s.view = 'all'; s.layout = 'board'; window.render(); } catch (e) {}
    renderTabs();
  }

  /* ========================================= 6. 频道管理（增删排序）== */
  function openChannels() {
    closeSheet();
    var old = q('#rbCM'); if (old) old.parentNode.removeChild(old);
    var wrap = mk('div', '', '');
    wrap.id = 'rbCM';
    wrap.innerHTML =
      '<div class="rbcm-mask"></div>' +
      '<div class="rbcm-box">' +
        '<div class="rbcm-h"><b>频道管理</b><button class="rbcm-x" id="rbcmX">✕</button></div>' +
        '<div class="rbcm-tip">勾选后显示在顶部 Tab 栏 · ↑↓ 调顺序 · ✕ 删除自定义频道</div>' +
        '<div class="rbcm-list" id="rbcmList"></div>' +
        '<div class="rbcm-add"><input id="rbcmIn" placeholder="新增频道（如：汽车 / 教育）" maxlength="8"><button id="rbcmAdd">添加</button></div>' +
        '<div class="rbcm-f"><button class="rbcm-done" id="rbcmDone">完成</button></div>' +
      '</div>';
    document.body.appendChild(wrap);

    function paint() {
      var box = q('#rbcmList', wrap); if (!box) return;
      var cats = catsAll();
      var hid = [];
      try { hid = window.hiddenCats ? window.hiddenCats() : []; } catch (e) {}
      box.innerHTML = cats.length ? cats.map(function (c, i) {
        var off = hid.indexOf(c) >= 0;
        return '<div class="rbcm-row" data-c="' + esc(c) + '">' +
          '<label class="rbcm-ck"><input type="checkbox" ' + (off ? '' : 'checked') + ' data-ck="' + esc(c) + '"><span>' + esc(c) + '</span></label>' +
          '<span class="rbcm-ops">' +
          '<button data-mv="-1" ' + (i === 0 ? 'disabled' : '') + '>↑</button>' +
          '<button data-mv="1" ' + (i === cats.length - 1 ? 'disabled' : '') + '>↓</button>' +
          '<button data-del="' + esc(c) + '">✕</button></span></div>';
      }).join('') : '<div class="rbcm-empty">还没有自定义频道</div>';
    }

    function apply() {
      try {
        window.saveCfg && window.saveCfg();
        window.refreshCats && window.refreshCats();
        window.renderCats && window.renderCats();
        window.renderSidebar && window.renderSidebar();
        window.render && window.render();
      } catch (e) {}
      TB.boardSig = ''; TB.listSig = '';
      renderTabs();
      paint();
    }

    paint();
    wrap.addEventListener('click', function (e) {
      if (e.target.classList.contains('rbcm-mask')) wrap.parentNode.removeChild(wrap);
      var b = e.target.closest ? e.target.closest('button') : null;
      if (!b) return;
      var cs = catsAll();
      if (b.id === 'rbcmX' || b.id === 'rbcmDone') { wrap.parentNode.removeChild(wrap); return; }
      if (b.id === 'rbcmAdd') {
        var inp = q('#rbcmIn', wrap);
        var v = (inp.value || '').trim();
        if (!v) { toast('请输入频道名'); return; }
        if (v === '全部' || cs.indexOf(v) >= 0) { toast('该频道已存在'); return; }
        cs.push(v);
        inp.value = '';
        apply();
        toast('已添加频道「' + v + '」');
        return;
      }
      var mv = b.getAttribute('data-mv');
      if (mv) {
        var row = b.closest('.rbcm-row');
        var c0 = row.getAttribute('data-c');
        var i = cs.indexOf(c0), j = i + (mv === '1' ? 1 : -1);
        if (i < 0 || j < 0 || j >= cs.length) return;
        cs.splice(j, 0, cs.splice(i, 1)[0]);
        apply();
        return;
      }
      var del = b.getAttribute('data-del');
      if (del) {
        if (!confirm('删除频道「' + del + '」？频道里的新闻源不会删除，会回到「综合」。')) return;
        var k = cs.indexOf(del);
        if (k >= 0) cs.splice(k, 1);
        try {
          (S().cfg.sources || []).forEach(function (x) { if (x.cat === del) x.cat = '综合'; });
          if (window.hiddenCats) {
            var h = window.hiddenCats(), p = h.indexOf(del);
            if (p >= 0) h.splice(p, 1);
          }
        } catch (e) {}
        apply();
        return;
      }
    }, false);
    wrap.addEventListener('change', function (e) {
      var ck = e.target;
      if (!ck || ck.type !== 'checkbox') return;
      var c = ck.getAttribute('data-ck'), on = !!ck.checked;
      /* V8.0.9：勾选不只是让 Tab 出现一个名字——要把这个分类下的源一起打开；
         取消勾选就等于把分类和它下面的源一起隐藏。恢复时分类和源都排到最后，不打乱原顺序。 */
      try {
        var cfg = S().cfg, st = cfg.settings || {};
        var h = (window.hiddenCats ? window.hiddenCats() : []).slice();
        var has = window.catHas || function (s, cc) { return (s.cat || '').indexOf(cc) >= 0; };
        if (on) {
          var i = h.indexOf(c); if (i >= 0) h.splice(i, 1);
          var un = (st.unhideCats || []).slice(); if (un.indexOf(c) < 0) un.push(c);
          st.hideCats = h; st.unhideCats = un;
          (cfg.sources || []).forEach(function (s) { if (s && has(s, c)) s.enabled = true; });
          var cs = (st.cats || []).slice(), k = cs.indexOf(c);
          if (k >= 0) cs.splice(k, 1);
          cs.push(c); st.cats = cs;
          var mine = [], rest = [];
          (cfg.sources || []).forEach(function (s) { (s && has(s, c) ? mine : rest).push(s); });
          cfg.sources = rest.concat(mine);
        } else {
          if (h.indexOf(c) < 0) h.push(c);
          st.hideCats = h;
          (cfg.sources || []).forEach(function (s) { if (s && has(s, c)) s.enabled = false; });
        }
      } catch (er) {}
      apply();
      toast(on ? ('已显示「' + c + '」及分类下的源') : ('已隐藏「' + c + '」及分类下的源'));
    }, false);
  }

  /* ================================================ 7. 长按菜单 == */
  var sheet = null, sheetItem = null;

  function buildSheet() {
    if (sheet) return sheet;
    sheet = mk('div', '', '');
    sheet.id = 'rbSheet';
    sheet.innerHTML =
      '<div class="sh-mask"></div>' +
      '<div class="sh-box">' +
        '<div class="sh-title" id="rbShTitle"></div>' +
        '<button data-a="fav">' + ICON.star + '<span>收藏</span></button>' +
        '<button data-a="share">' + ICON.share + '<span>转发</span></button>' +
        '<button data-a="copy">' + ICON.link + '<span>复制链接</span></button>' +
        '<button data-a="open">' + ICON.open + '<span>浏览器打开</span></button>' +
        '<button data-a="cancel" class="sh-cancel">取消</button>' +
      '</div>';
    document.body.appendChild(sheet);
    sheet.addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('button') : null;
      if (!b) { if (e.target.classList.contains('sh-mask')) closeSheet(); return; }
      var a = b.getAttribute('data-a');
      if (a === 'cancel') { closeSheet(); return; }
      var it = sheetItem;
      if (!it) { closeSheet(); return; }
      it.__rbSkip = 0;                     /* 别把菜单里的点击也吞掉 */
      var url = it.getAttribute('data-url') || '';
      var btitle = it.getAttribute('data-tt') || '';
      if (a === 'fav' || a === 'share') {
        var btn = q('[data-act="' + a + '"]', it);
        if (btn) { btn.click(); toast(a === 'fav' ? '已更新收藏' : '已唤起转发'); }
        else if (a === 'fav') {
          try {
            window.toggleFav && window.toggleFav({
              title: btitle, url: url,
              src: it.getAttribute('data-src') || '', srcName: it.getAttribute('data-src') || '',
              heatText: it.getAttribute('data-ht') || ''
            });
          } catch (er) { toast('收藏失败'); }
        } else {
          try { if (N.share) N.share(btitle, url); else if (navigator.share) navigator.share({ title: btitle, url: url }); }
          catch (er) {}
        }
      } else if (a === 'copy') {
        try { if (N.copyText) N.copyText(url); else if (navigator.clipboard) navigator.clipboard.writeText(url); } catch (er) {}
        toast('链接已复制');
      } else if (a === 'open') {
        try { if (N.openUrl) N.openUrl(url); else window.location.href = url; } catch (er) {}
      }
      closeSheet();
    }, false);
    return sheet;
  }

  function openSheet(it) {
    if (!it) return;
    sheetItem = it;
    var t = q('.tt, h3, .bt', it);
    var txt = (t ? t.textContent : '') || it.getAttribute('data-tt') || '';
    txt = txt.replace(/【\(机翻\)】/g, '').trim();
    buildSheet();
    q('#rbShTitle', sheet).textContent = txt.slice(0, 60);
    sheet.classList.add('on');
    document.body.classList.add('rbSheetOn');
  }
  function closeSheet() {
    if (!sheet) return;
    sheet.classList.remove('on');
    document.body.classList.remove('rbSheetOn');
    sheetItem = null;
  }
  window.__rbOpenSheet = function (idx) {
    var it = qa('#content .row, #content .card, #content .hcard, #content .bitem')[idx || 0];
    openSheet(it);
  };

  function bindLongPress(root) {
    qa('.row, .card, .hcard, .bitem', root).forEach(function (it) {
      if (it.__rbLp) return;
      it.__rbLp = 1;
      var tm = null, sx = 0, sy = 0, moved = false;
      it.addEventListener('touchstart', function (e) {
        if (e.touches.length !== 1) return;
        sx = e.touches[0].clientX; sy = e.touches[0].clientY; moved = false;
        clearTimeout(tm);
        tm = setTimeout(function () {
          if (moved) return;
          it.__rbSkip = 1;
          setTimeout(function () { it.__rbSkip = 0; }, 800);   /* 只吞掉长按抬手那一下 click */
          openSheet(it);
          try { if (navigator.vibrate) navigator.vibrate(12); } catch (er) {}
        }, 460);
      }, { passive: true });
      it.addEventListener('touchmove', function (e) {
        if (Math.abs(e.touches[0].clientX - sx) > 9 || Math.abs(e.touches[0].clientY - sy) > 9) {
          moved = true; clearTimeout(tm);
        }
      }, { passive: true });
      it.addEventListener('touchend', function () { clearTimeout(tm); }, { passive: true });
      it.addEventListener('touchcancel', function () { clearTimeout(tm); }, { passive: true });
      it.addEventListener('click', function (e) {
        if (it.__rbSkip) { it.__rbSkip = 0; e.preventDefault(); e.stopPropagation(); }
      }, true);
      /* 桌面/调试：右键也能出菜单 */
      it.addEventListener('contextmenu', function (e) { e.preventDefault(); openSheet(it); }, false);
    });
  }

  /* ====================================== 8. 渲染后处理（去重/紧凑）== */
  function norm(s) {
    return String(s || '').replace(/【[^】]*】/g, '').replace(/[\s\u3000·・.,，。:：;；!！?？'"“”‘’()（）\-—…]/g, '');
  }

  function dedupeOne(it) {
    var t = q('.tt, h3', it);
    if (!t) return;
    var orig = '';
    for (var i = 0; i < t.childNodes.length; i++) {
      if (t.childNodes[i].nodeType === 3) orig += t.childNodes[i].nodeValue;
    }
    var o = norm(orig);
    qa('.zh-tr, .ghzh', t).forEach(function (z) {
      var v = norm(z.textContent);
      if (!v) { z.style.display = 'none'; return; }
      if (!o) { z.style.display = ''; return; }
      if (v === o || (o.length > 6 && v.indexOf(o) === 0) || (v.length > 6 && o.indexOf(v) === 0)) {
        z.style.display = 'none';      /* 中文题目只留一遍 */
      } else {
        z.style.display = '';
      }
    });
  }

  function renumber() {
    var s = S();
    if (!s || s.view !== 'all' || s.layout !== 'list') return;
    qa('#content .row').forEach(function (r, i) {
      var k = q('.rk', r);
      if (!k) return;
      var n = i + 1;
      if (k.textContent === String(n) && k.className.indexOf('r') >= 0) return;
      k.textContent = n;
      k.className = 'rk' + (n === 1 ? ' r1' : n === 2 ? ' r2' : n === 3 ? ' r3' : '');
    });
  }

  function afterRender() {
    var c = q('#content');
    if (!c) return;
    qa('.row, .card, .hcard', c).forEach(dedupeOne);
    try { renumber(); } catch (e) {}
    bindLongPress(c);
    try { applyNotify(); } catch (e) {}    /* 失败通知默认屏蔽：渲染后清掉粉色条 */
    paintIndicatorIfNeeded();
  }

  function paintIndicatorIfNeeded() {
    var host = q('#rbTabs');
    if (host && host.style.display !== 'none') paintIndicator(host, true);
  }

  /* ======================================= 9. 侧栏（作者行/紧凑）== */
  function fixBrand() {
    var b = q('.brand');
    if (!b) return;
    var bys = qa('.by', b);
    if (bys.length >= 2) {
      bys[0].textContent = '作者：七度 · 愿你的信息流清爽一点，别再被推荐算法牵着走。';
      bys[0].setAttribute('style', 'font-size:calc(var(--fs) * 0.7);line-height:1.5;margin-top:2px;color:var(--sub)');
      for (var i = 1; i < bys.length; i++) bys[i].parentNode.removeChild(bys[i]);
    }
    var old = q('#rbApkVer');
    if (old) old.parentNode.removeChild(old);
  }

  /* ================================================ 10. 抽屉/返回键 == */
  function sideEl() { return q('#sidebar'); }
  function sideOpen() { var s = sideEl(); return !!(s && s.classList.contains('open')); }
  function openSide() {
    var s = sideEl(); if (!s) return;
    s.classList.add('open');
    document.body.classList.add('rbSide');
  }
  function closeSide() {
    var s = sideEl(); if (!s) return;
    s.classList.remove('open');
    document.body.classList.remove('rbSide');
  }
  function toggleSide() { if (sideOpen()) closeSide(); else openSide(); }

  function ensureMenu() {
    var tb = q('.topbar');
    if (!tb) return;
    if (!q('#rbMenu')) {
      var b = mk('button', 'ib', '');
      b.id = 'rbMenu';
      b.setAttribute('aria-label', '菜单');
      b.innerHTML = ICON.more;
      b.onclick = function (ev) { ev.stopPropagation(); toggleSide(); };
      tb.insertBefore(b, tb.firstChild);
    }
    if (!q('#rbSideMask')) {
      var m = mk('div', '', '');
      m.id = 'rbSideMask';
      m.onclick = closeSide;
      document.body.appendChild(m);
    }
    ['#navAll', '#navFav', '#navHist', '#catRow', '#srcList'].forEach(function (sel) {
      var n = q(sel);
      bind(n, 'close', 'click', function () { setTimeout(closeSide, 120); });
    });
    ['#btnAdd', '#btnSet'].forEach(function (sel) {
      var n = q(sel);
      bind(n, 'close', 'click', function () { setTimeout(closeSide, 120); });
    });
  }

  window.__rbBack = function () {
    if (q('#rbCM')) { var cm = q('#rbCM'); cm.parentNode.removeChild(cm); return true; }
    if (sheet && sheet.classList.contains('on')) { closeSheet(); return true; }
    var mask = q('#mask');
    if (mask && mask.classList.contains('on')) {
      try { window.closeModal ? window.closeModal() : mask.classList.remove('on'); }
      catch (e) { mask.classList.remove('on'); }
      return true;
    }
    if (sideOpen()) { closeSide(); return true; }
    return false;
  };

  /* 滚动时悬浮条淡出，避免挡住标题文字 */
  function bindRailDim() {
    var c = q('#content'), rail = q('#rbRail');
    if (!c || !rail || c.__rbDim) return;
    c.__rbDim = 1;
    var t = null;
    c.addEventListener('scroll', function () {
      rail.classList.add('dim');
      clearTimeout(t);
      t = setTimeout(function () { rail.classList.remove('dim'); }, 650);
    }, { passive: true });
  }

  /* ================================================ 11. 手势/滚动 == */
  function bindSwipe() {
    var c = q('#content');
    if (!c || c.__rbSw) return;
    c.__rbSw = 1;
    var x0 = 0, y0 = 0, dx = 0, t0 = 0, lock = 0;
    c.addEventListener('touchstart', function (e) {
      if (e.touches.length !== 1) return;
      x0 = e.touches[0].clientX; y0 = e.touches[0].clientY;
      dx = 0; t0 = Date.now(); lock = 0;
    }, { passive: true });
    c.addEventListener('touchmove', function (e) {
      if (e.touches.length !== 1) return;
      dx = e.touches[0].clientX - x0;
      var dy = e.touches[0].clientY - y0;
      if (!lock) {
        if (Math.abs(dy) > Math.abs(dx) + 8) { lock = 2; }        /* 竖向滚动：不拦 */
        else if (Math.abs(dx) > 12) { lock = 1; }
      }
      if (lock === 1 && Math.abs(dx) < 90) {
        var host = tabHost(), ind = host ? q('.tb-ind', host) : null;
        if (ind) { ind.style.transition = 'none'; ind.style.opacity = '.55'; }
      }
    }, { passive: true });
    c.addEventListener('touchend', function () {
      var host = tabHost(), ind = host ? q('.tb-ind', host) : null;
      if (ind) ind.style.opacity = '';
      if (lock === 1 && Math.abs(dx) > 64 && Date.now() - t0 < 1000) stepTab(dx < 0 ? 1 : -1);
      else paintIndicatorIfNeeded();
      dx = 0; lock = 0;
    }, { passive: true });
  }

  /* ================================================= 12. 文案纠正 == */
  function replaceText(root, pairs) {
    try {
      var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
      var n;
      while ((n = w.nextNode())) {
        var t = n.nodeValue, o = t;
        for (var i = 0; i < pairs.length; i++) {
          if (t.indexOf(pairs[i][0]) >= 0) t = t.split(pairs[i][0]).join(pairs[i][1]);
        }
        if (t !== o) n.nodeValue = t;
      }
    } catch (e) {}
  }

  var OFF_HINT = '翻译顺序：已下载的 ML Kit 端侧模型（离线、更准）→ 在线神经翻译 → 内置英汉词库兜底。' +
    '断网也能出中文；模型只有点了下面的「下载模型」才会下载，装好后完全离线。';

  /* V7.9.3：翻译引擎面板 —— 真正能下载/删除 ML Kit 模型
     V7.9.4：模型服务器（Google）在国内常连不通，这里补上代理设置 + 网络自检，
             失败时给出可操作的原因，而不是一句「模型不可用」 */
  var probeHtml = '';

  function mlStatusText() {
    if (mlState === 'ready') return '✅ 已就绪：Google ML Kit 英→中 端侧模型（完全离线，不耗流量）';
    if (mlState === 'downloading') return '⏳ 正在下载模型…（约 35MB，请保持联网，别退出应用）';
    /* V8.2.6：翻译本来就由「在线翻译 + 内置词库」保证可用，端侧模型只是可选的增强。
       不再提示「未下载」，也不弹下载失败恐吓；无 Google 服务时如实说明并引导用在线翻译。 */
    if (mlState === 'unavailable') {
      return '✅ 翻译已可用：在线翻译 + 内置英汉词库。<br><span class="rb-off-tip">本机没有 Google Play 服务，无法下载端侧增强模型；不影响正常翻译，无需任何操作。</span>';
    }
    if (mlState === 'error') {
      return '✅ 翻译已可用：在线翻译 + 内置英汉词库。<br><span class="rb-off-tip">端侧增强模型下载失败（' + (mlMsg || '网络不通') + '），不影响正常翻译，可继续用在线翻译。</span>';
    }
    return '✅ 翻译已可用：在线翻译 + 内置英汉词库（无需下载模型即可正常翻译）；端侧模型为可选增强，下载后断网也能翻。';
  }

  function refreshOffBox() {
    var box = q('#offBox');
    if (!box) return;
    var px = '';
    try { px = (N.getProxy && N.getProxy()) || ''; } catch (e) { px = ''; }
    var html = '<div class="rb-off">' +
      '<div class="rb-off-st">' + mlStatusText() + '</div>' +
      '<div class="rb-off-btns">' +
      (mlState === 'ready'
        ? '<button class="rb-off-b" id="rbOffDel">删除模型</button>'
        : '<button class="rb-off-b' + (mlState === 'idle' ? ' primary' : '') + '" id="rbOffDl"' + (mlState === 'downloading' ? ' disabled' : '') + '>' +
          (mlState === 'downloading' ? '下载中…' : '下载端侧模型（可选，约 35MB）') + '</button>') +
      '<button class="rb-off-b" id="rbOffRe">重新检测</button>' +
      '<button class="rb-off-b" id="rbOffNet">网络自检</button>' +
      '</div>' +
      '<div class="rb-off-px">' +
      '<input id="rbPxIn" class="rb-off-in" placeholder="下载代理，如 127.0.0.1:7890（留空=直连）" value="' + px + '" spellcheck="false">' +
      '<button class="rb-off-b" id="rbPxSave">保存并重试</button>' +
      '</div>' +
      '<div class="rb-off-note">下载一次即可，之后完全离线；建议在 Wi-Fi 下进行。代理只影响本应用的模型下载。</div>' +
      '<div id="rbOffProbe">' + probeHtml + '</div>' +
      '</div>';
    /* 页面自己的状态回调会异步覆盖这块，所以每次都看 DOM 里有没有我们的按钮，没有就重画 */
    var need = (mlState === 'ready') ? '#rbOffDel' : '#rbOffDl';
    if (!q(need, box) || !q('#rbOffRe', box) || !q('#rbPxIn', box)) box.innerHTML = html;
    var dl = q('#rbOffDl', box);
    if (dl) dl.onclick = function () {
      if (!N.mlPrewarm) { toast('当前系统不支持端侧翻译模型'); return; }
      try { N.mlPrewarm(); } catch (e) {}
      mlState = 'downloading'; mlMsg = '';
      refreshOffBox();
    };
    var del = q('#rbOffDel', box);
    if (del) del.onclick = function () {
      try { N.mlDelete && N.mlDelete(); } catch (e) {}
      mlState = 'idle'; probeHtml = ''; refreshOffBox(); toast('已删除离线模型');
    };
    var re = q('#rbOffRe', box);
    if (re) re.onclick = function () { recheckMl(); toast('已重新检测'); };
    var sv = q('#rbPxSave', box);
    if (sv) sv.onclick = function () {
      var inp = q('#rbPxIn', box);
      var v = inp ? (inp.value || '').trim() : '';
      if (v && !/^[^\s:]+:\d{1,5}$/.test(v)) { toast('格式应为 主机:端口，如 127.0.0.1:7890'); return; }
      try { N.setProxy && N.setProxy(v); } catch (e) {}
      mlMsg = ''; probeHtml = '';
      toast(v ? ('代理已设为 ' + v + '，开始下载…') : '已切换为直连，开始下载…');
      try { N.mlPrewarm && N.mlPrewarm(); } catch (e) {}
      mlState = 'downloading';
      refreshOffBox();
    };
    var nb = q('#rbOffNet', box);
    if (nb) nb.onclick = function () {
      if (!N.mlProbe) { toast('当前版本不支持自检'); return; }
      probeHtml = '<div class="rb-off-tip">正在测试…</div>';
      refreshOffBox();
      try { N.mlProbe('p' + (++mlSeq)); } catch (e) {}
    };
  }

  window.__mlProbe = function (id, json) {
    var d = {};
    try { d = JSON.parse(json) || {}; } catch (e) {}
    var its = d.items || [];
    var lines = its.map(function (x) {
      var ok = !!x.ok;
      var detail = ok ? ('连通 ' + (x.code || '') + ' · ' + (x.ms || 0) + 'ms') : ('失败：' + (x.err || '超时'));
      return '<div class="' + (ok ? 'rb-ok' : 'rb-bad') + '">' + (ok ? '✓ ' : '✕ ') + (x.name || '') + ' · ' + detail + '</div>';
    }).join('');
    var g = its[0] || {};
    var verdict = g.ok
      ? '网络能到 Google：如果模型仍下载失败，多半是系统时间/存储问题，可点「重新检测」再试。'
      : '连不上 Google：请开启代理（手机端建议用全局/TUN 模式，或在上面的输入框填 HTTP 代理后点「保存并重试」）。';
    probeHtml = '<div class="rb-off-probe">' + lines +
      '<div class="rb-off-tip">' + verdict + '（当前代理：' + ((d.proxy || '') || '未设置') + '）</div></div>';
    refreshOffBox();
  };


  function recheckMl() {
    try {
      var mj = JSON.parse((N.mlStatus && N.mlStatus()) || '{}');
      if (mj && mj.ready) { mlState = 'ready'; }
    } catch (e) {}
    refreshOffBox();
  }

  function fixOfflineText() {
    var box = q('#offBox');
    if (box) {
      var field = box.closest ? box.closest('.field') : null;
      var hint = field ? q('.hint', field) : null;
      /* 注意：这里会改动 DOM，而 #mBody 挂着 MutationObserver —— 必须先比对再写，
         否则「写入 → 观察器 → 再写入」会死循环把渲染线程卡住 */
      if (hint && hint.textContent !== OFF_HINT) hint.textContent = OFF_HINT;
      var lb = field ? q('.lb', field) : null;
      if (lb && lb.firstChild && lb.firstChild.nodeType === 3 && lb.firstChild.nodeValue !== '离线翻译模型') {
        lb.firstChild.nodeValue = '离线翻译模型';
      }
      refreshOffBox();
      /* 「英文标题翻译显示」的说明也按安卓口径改写 */
      var gen = document.getElementById('mBody');
      if (gen) replaceText(gen, [
        ['本机离线引擎优先，未安装时走在线引擎', '已下载 ML Kit 模型时优先离线翻译，其次在线，最后内置词库'],
        ['本机离线引擎优先', '已下载模型时优先离线翻译'],
        ['Marian + CTranslate2 端侧模型（英→中，约 68MB）', 'Google ML Kit 端侧模型（英→中，约 35MB）'],
        ['Marian + CTranslate2', 'ML Kit 端侧模型']
      ]);
      var del = q('#offDel', box);
      if (del && del.style.display !== 'none') del.style.display = 'none';
    }
    fixNotifyField();
    hideDesktopFields();
  }

  /* ============ V7.9.3：失败通知（粉色条）默认关闭，需单独打开 ============ */
  var NOTIFY_ON = (ls('rb_notify', '0') === '1');

  function applyNotify() {
    try { document.body.classList.toggle('rb-no-notify', !NOTIFY_ON); } catch (e) {}
    if (!NOTIFY_ON) {
      qa('.err-bar,.err-list').forEach(function (n) { if (n && n.parentNode) n.parentNode.removeChild(n); });
    }
  }

  function fixNotifyField() {
    var body = q('#mBody'); if (!body) return;
    var field = null;
    qa('.field', body).forEach(function (f) {
      var lb = q('.lb', f);
      if (lb && lb.textContent.indexOf('抓取失败通知') >= 0) field = f;
    });
    if (!field || field._rbNotify) return;
    field._rbNotify = 1;
    field.innerHTML = '<div class="lb">抓取失败通知（粉色提示条）' +
      '<div class="hint">默认关闭：任何抓取失败都不弹提示（网页版有提示也会被屏蔽），只在「新闻源」里标黄点。需要时再打开</div></div>' +
      '<div class="ctl"><button class="pill' + (NOTIFY_ON ? ' on' : '') + '" data-n="1">打开</button>' +
      '<button class="pill' + (!NOTIFY_ON ? ' on' : '') + '" data-n="0">关闭</button></div>';
    qa('.pill', field).forEach(function (b) {
      b.onclick = function () {
        NOTIFY_ON = b.getAttribute('data-n') === '1';
        lsSet('rb_notify', NOTIFY_ON ? '1' : '0');
        qa('.pill', field).forEach(function (x) { x.classList.toggle('on', x === b); });
        applyNotify();
      };
    });
  }

  function hideDesktopFields() {
    var body = q('#mBody');
    if (!body) return;
    var names = ['关闭窗口时', '窗口形式', '托盘'];
    qa('.field', body).forEach(function (f) {
      var lb = q('.lb', f);
      if (!lb) return;
      var t = (lb.textContent || '').trim();
      for (var i = 0; i < names.length; i++) {
        if (t.indexOf(names[i]) === 0) { f.style.display = 'none'; return; }
      }
    });
  }

  function enhanceGuide() {
    var body = q('#mBody');
    if (!body) return;
    if (!q('#mTabs button.on[data-t="guide"]')) return;
    replaceText(body, [
      ['本机离线模型（Marian + CTranslate2）', '内置英汉词库（离线）'],
      ['Marian + CTranslate2', '内置词库'],
      ['下载离线模型（约 68MB）', '无需下载'],
      ['下载离线模型', '无需下载'],
      ['内置离线模型', '内置词库翻译'],
      ['约 68MB', '随包内置'],
      ['左侧点分类查看不同榜单', '点左上角 ☰ 打开分类看不同榜单'],
      ['左侧点分类', '点左上角 ☰ 打开分类']
    ]);
    if (q('#rbGuideTip')) return;
    var tip = mk('div', 'tip', '');
    tip.id = 'rbGuideTip';
    tip.style.marginTop = '10px';
    tip.innerHTML = '<b>安卓版专属</b><br>' +
      '· 顶部横向 Tab：看板模式是分类频道（左滑/右滑切换，首尾循环），列表模式是有效新闻源；<br>' +
      '· Tab 最右侧「☰」= 频道管理，可增删、调顺序、隐藏频道；<br>' +
      '· 右下贴边悬浮条：🔊 朗读 / 刷新 / 翻译 / 设置；左下 ☰ 打开分类、新闻源与设置；<br>' +
      '· 新闻标题<b>长按</b>：收藏 / 转发 / 复制链接 / 浏览器打开；<br>' +
      '· 英文标题由内置词库离线直译（随包，无需下载），联网时自动用在线翻译润色；<br>' +
      '· 返回键：先关弹窗 / 抽屉，再退出。';
    body.appendChild(tip);
  }

  var mo = null;
  try {
    mo = new MutationObserver(function () { fixOfflineText(); enhanceGuide(); });
    document.addEventListener('DOMContentLoaded', function () {
      var c = q('#mBody');
      if (mo && c) mo.observe(c, { childList: true, subtree: true });
    });
  } catch (e) {}

  /* ============================================== 13. 外链 → 系统浏览器 == */
  window.open = function (u) {
    if (u) { try { N.openUrl ? N.openUrl(u) : (window.location.href = u); } catch (e) {} }
    return null;
  };
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest ? e.target.closest('a') : null;
    if (!a) return;
    var href = a.getAttribute('href') || '';
    if (a.getAttribute('target') === '_blank' && /^https?:/i.test(href)) {
      e.preventDefault();
      try { N.openUrl && N.openUrl(href); } catch (err) {}
    }
  }, true);

  /* ================================================== 14. 接管 render == */
  var origRender = null;
  function hookRender() {
    if (origRender || !window.render) return;
    origRender = window.render;
    window.render = function () {
      var s0 = S();
      if (s0 && TB.ad) TB.ad = false;   /* V7.9.3：广告页已并入「推广」分类 */
      var r = origRender.apply(this, arguments);
      try { afterRender(); } catch (e) {}
      try { renderTabs(); } catch (e) {}
      return r;
    };
  }

  /* ==================================================== 15. 启动 == */
  function boot() {
    ensureMenu();
    buildTopbar();
    buildRail();
    fixBrand();
    applyNotify();
    hookRender();
    tabHost();
    bindSwipe();
    bindRailDim();

    /* 恢复上次选中的 Tab */
    try {
      var s = S();
      if (s) {
        var c = ls('rb_tab_cat', '');
        if (c && s.view === 'all') {
          var ok = false;
          try { ok = (window.visibleCatsList ? window.visibleCatsList() : []).indexOf(c) >= 0; } catch (e) {}
          if (ok) s.cat = c;
        }
        if (ls('rb_tab_ad', '0') === '1') lsSet('rb_tab_ad', '0');   /* V7.9.3：旧版广告 Tab 已废弃 */
        var sid = ls('rb_tab_src', '');
        if (sid && sid !== 'all' && s.view === 'all' && (s.cfg.sources || []).some(function (x) { return x.id === sid && x.enabled; })) {
          s.view = sid;
        }
      }
    } catch (e) {}

    renderTabs();
    try { afterRender(); } catch (e) {}

    /* 设置面板打开后纠正文案 / 隐藏电脑端选项 */
    ['btnSet', 'btnSet2', 'btnAdd'].forEach(function (id) {
      var n = q('#' + id);
      bind(n, 'fix', 'click', function () {
        setTimeout(function () { fixOfflineText(); enhanceGuide(); }, 320);
        setTimeout(function () { fixOfflineText(); enhanceGuide(); }, 900);
      });
    });

    var host = q('#rbTabs');
    if (host) {
      host.addEventListener('scroll', function () {}, { passive: true });
    }

    /* 侧栏重建后：作者行仍要合并、分类 chip 仍要紧凑（纯 CSS） */
    var sb = q('#sidebar');
    if (sb) {
      try {
        new MutationObserver(function () { fixBrand(); }).observe(sb, { childList: true, subtree: true });
      } catch (e) {}
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  window.addEventListener('rb:reinject', function () {
    try { ensureMenu(); buildTopbar(); buildRail(); hookRender(); renderTabs(); afterRender(); } catch (e) {}
  });
})();
