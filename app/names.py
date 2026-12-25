"""武器、点位、结束原因等的中文名。点位名可在「点位名称.json」里改。"""
import json
from pathlib import Path

WEAPON = {
 'ak47':'AK-47','m4a1':'M4A4','m4a1_silencer':'M4A1-S','awp':'AWP','ssg08':'SSG 08','deagle':'沙鹰','glock':'格洛克',
 'usp_silencer':'USP-S','hkp2000':'P2000','p2000':'P2000','p250':'P250','fiveseven':'FN57','tec9':'Tec-9','cz75a':'CZ75','elite':'双持贝瑞塔','revolver':'R8',
 'famas':'法玛斯','galilar':'加利尔','sg556':'SG 553','aug':'AUG','scar20':'SCAR-20','g3sg1':'G3SG1','mp9':'MP9','mac10':'MAC-10',
 'mp7':'MP7','mp5sd':'MP5-SD','ump45':'UMP-45','p90':'P90','bizon':'PP-野牛','nova':'新星','xm1014':'XM1014','mag7':'MAG-7','sawedoff':'截短霰弹枪',
 'negev':'内格夫','m249':'M249','taser':'电击枪','knife':'刀','hegrenade':'手雷','inferno':'燃烧弹','molotov':'燃烧弹','incgrenade':'燃烧弹',
 'flashbang':'闪光弹','smokegrenade':'烟雾弹','decoy':'诱饵弹','world':'坠落/环境','planted_c4':'C4 爆炸','c4':'C4','':'无'}
RIFLE={'ak47','m4a1','m4a1_silencer','famas','galilar','sg556','aug'}
SNIPER={'awp','ssg08','scar20','g3sg1'}
PISTOL={'deagle','glock','usp_silencer','hkp2000','p2000','p250','fiveseven','tec9','cz75a','elite','revolver'}
SMG={'mp9','mac10','mp7','mp5sd','ump45','p90','bizon'}
HEAVY={'nova','xm1014','mag7','sawedoff','negev','m249'}
GUNS=RIFLE|SNIPER|PISTOL|SMG|HEAVY
NADE_W={'hegrenade','inferno','molotov','incgrenade','flashbang','smokegrenade','decoy'}
MAXSPEED={'ak47':215,'m4a1':225,'m4a1_silencer':225,'galilar':215,'famas':220,'sg556':210,'aug':220,'awp':200,'ssg08':230,'scar20':215,'g3sg1':215,
 'deagle':230,'revolver':220,'glock':240,'usp_silencer':240,'hkp2000':240,'p2000':240,'p250':240,'fiveseven':240,'tec9':240,'cz75a':240,'elite':240,
 'mp9':240,'mac10':240,'mp7':220,'mp5sd':235,'ump45':230,'p90':230,'bizon':240,'nova':220,'xm1014':215,'mag7':225,'sawedoff':210,'negev':150,'m249':195}
NADE={'flashbang':'闪光弹','smoke':'烟雾弹','he':'手雷','molotov':'燃烧弹','incendiary':'燃烧弹','decoy':'诱饵弹'}
BUY={'pistol':'手枪局','eco':'ECO','force':'强起/半起','full':'全起'}
MAPS={'de_mirage':'Mirage 荒漠迷城','de_inferno':'Inferno 炼狱小镇','de_dust2':'Dust2 炙热沙城','de_nuke':'Nuke 核子危机','de_ancient':'Ancient 远古遗迹',
 'de_anubis':'Anubis 阿努比斯','de_overpass':'Overpass 死亡游乐园','de_train':'Train 列车停放站','de_vertigo':'Vertigo 殒命大厦','de_cache':'Cache 死城之谜'}

GENERIC={'TSpawn':'匪家','CTSpawn':'警家','BombsiteA':'A 包点','BombsiteB':'B 包点','Middle':'中路','Mid':'中路','TopofMid':'中路上端','LowerMid':'中路下端',
 'SecondMid':'二中','Connector':'连接','Catwalk':'A 小','LongA':'A 大','LongDoors':'A 大门','ARamp':'A 坡','TRamp':'匪坡','BDoors':'B 门','MidDoors':'中门',
 'Apartments':'二楼','Banana':'香蕉道','Pit':'大坑','Heaven':'天堂','Hell':'地狱','Ramp':'铁板/坡道','Outside':'外场','Lobby':'大厅','Secret':'K1 密道','Water':'水下',
 'Tunnel':'隧道','Tunnels':'隧道','UpperTunnel':'B 洞上层','LowerTunnel':'B 洞下层','OutsideTunnel':'B 洞外','OutsideLong':'A 大外','ShortStairs':'A 小楼梯','ExtendedA':'A 小平台',
 'Side':'侧道','UnderA':'A 点下方','Hole':'B 狗洞','TunnelStairs':'洞内楼梯','Library':'书房','Arch':'拱门','Kitchen':'厨房','Balcony':'阳台','Quad':'夹道','Graveyard':'墓地',
 'BackAlley':'后巷','SideAlley':'侧巷','Alley':'小巷','Ruins':'废墟','Bridge':'桥','Deck':'平台','Underpass':'下水道','Upstairs':'楼上','Stairs':'楼梯','Ladder':'梯子','Truck':'白车',
 'Garage':'车库','Roof':'房顶','Rafters':'横梁','Control':'控制室','Vending':'售货机','Vents':'通风管','Hut':'黄房','Squeaky':'铁门','Main':'主道','Street':'街道','Canal':'水道','Walkway':'走道','Fountain':'喷泉'}
PER_MAP={
 'de_mirage':{'Connector':'拱门','Jungle':'跳台','SnipersNest':'VIP 狙击位','Catwalk':'B 小','Apartments':'B 二楼','BackAlley':'B 二楼后巷','House':'B 二楼入口','Shop':'超市',
   'PalaceInterior':'A2 皇宫','PalaceAlley':'A2 入口','TRamp':'A1 坡道','Scaffolding':'脚手架','Stairs':'A 点楼梯','Underpass':'下水道','Truck':'白车','SideAlley':'匪家侧巷','Ladder':'VIP 梯子','TopofMid':'中路匪口'},
 'de_inferno':{'Apartments':'A 二楼','SecondMid':'二中','Balcony':'A 阳台','Quad':'A 点四箱','Ruins':'B 点废墟','Library':'书房','Arch':'拱门','Pit':'大坑','TopofMid':'中路上端','BackAlley':'侧道后巷',
   'Upstairs':'二楼内','Underpass':'地下道','Bridge':'匪家桥','TRamp':'匪坡','Deck':'A 二楼平台','Kitchen':'厨房'},
 'de_dust2':{'Catwalk':'A 小','ShortStairs':'A 小楼梯','ExtendedA':'A 小平台','LongA':'A 大','LongDoors':'A 大门','OutsideLong':'A 大匪口','Pit':'A 大坑','UpperTunnel':'B 洞上层','LowerTunnel':'B 洞下层',
   'OutsideTunnel':'B 洞外','BDoors':'B 门','Hole':'B 狗洞','MidDoors':'中门','TopofMid':'中路上端','ARamp':'A 坡','UnderA':'A 平台下','TRamp':'匪坡','Side':'侧道','TunnelStairs':'B 洞楼梯'},
 'de_nuke':{'Ramp':'铁板','Outside':'外场','Secret':'K1 密道','Lobby':'大厅','Hut':'黄房','HutRoof':'黄房顶','Squeaky':'铁门','Heaven':'天堂','Hell':'地狱','Garage':'车库','Silo':'匪家油罐','Trophy':'奖杯室',
   'Control':'控制室','Decon':'消毒间','Vents':'管道','Mini':'迷你','Tunnels':'B 隧道','Admin':'行政区','Observation':'观察室','Vending':'售货机','LockerRoom':'更衣室','Crane':'吊车','Catwalk':'外场天桥','Roof':'房顶','Rafters':'横梁'},
 'de_ancient':{'MainHall':'A 主道','House':'甜甜圈房','SideEntrance':'B 侧门','SideHall':'B 侧厅','Ramp':'B 坡','TSideLower':'匪侧下路','TSideUpper':'匪侧上路','Tunnel':'隧道','TopofMid':'中路上端','Water':'水下','Ruins':'废墟','Alley':'小巷'},
 'de_anubis':{'Canal':'水道','Bridge':'桥','Main':'A 主道','PalaceInterior':'宫殿','Connector':'连接','Heaven':'天堂','Street':'街道','Walkway':'走道','BackofB':'B 后','CTSideUpper':'警侧上路','TSideUpper':'匪侧上路','SnipersNest':'狙击位','MidDoors':'中门','Bricks':'砖堆'},
 'de_overpass':{'LongA':'A 大','Restroom':'厕所','Playground':'游乐场','Connector':'连接','Construction':'B 小工地','Water':'B 水道','Pipe':'水管','Canal':'下水道','LowerPark':'公园下段','UpperPark':'公园上段','BackofA':'A 后','SnipersNest':'狙击位','StorageRoom':'储藏室','Walkway':'走道','Bridge':'桥','Fountain':'喷泉','UnderA':'A 点下方','TStairs':'匪侧楼梯'},
 'de_train':{'Ivy':'藤蔓','TMain':'匪主道','Connector':'连接','BackofB':'B 后','ElectricalBox':'电箱','LongDog':'长狗洞','Dumpster':'垃圾箱','TSideUpper':'B 上层','TStairs':'匪侧楼梯','Entrance':'入口','Tunnels':'隧道'},
}
REASON={'target_bombed':'C4 爆炸','bomb_defused':'拆包成功','ct_win':'T 被全歼','terrorists_win':'CT 被全歼','target_saved':'时间耗尽','terrorists_surrender':'T 投降','ct_surrender':'CT 投降','cts_surrender':'CT 投降'}

_user=Path(__file__).resolve().parent.parent/'点位名称.json'
def user_names():
    try: return json.loads(_user.read_text(encoding='utf-8'))
    except Exception: return {}

def place(m, p, _c={}):
    if not p: return '未知区域'
    if 'u' not in _c: _c['u']=user_names()
    base=m.replace('_night','')
    return _c['u'].get(base,{}).get(p) or PER_MAP.get(base,{}).get(p) or GENERIC.get(p) or p

def wclean(w):
    w=(w or '').removeprefix('weapon_').removesuffix('_off')
    return 'knife' if w.startswith('knife') or w=='bayonet' else w
def weapon(w): 
    w=wclean(w); return WEAPON.get(w,w)
def wclass(w):
    w=wclean(w)
    return '步枪' if w in RIFLE else '狙击' if w in SNIPER else '手枪' if w in PISTOL else '冲锋枪' if w in SMG else '重武器' if w in HEAVY else '其他'
