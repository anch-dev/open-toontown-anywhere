"""Run:  OT_RESOURCES=<resources folder> python tests/bingo_night_sim.py      (needs Panda3D 1.10+; no window)

Plays Fish Bingo nights with the real client (DistributedPondBingoManager + BingoCardGui) wired straight to the real AI
(DistributedPondBingoManagerAI), headless. Every error, in a call, a task or an interval, is printed with its scenario."""
import sys, traceback, types, random
import os
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from panda3d.core import loadPrcFileData, getModelPath, Filename
loadPrcFileData('', 'window-type offscreen\nload-display p3tinydisplay\naudio-library-name null\nwin-size 800 600\n'
                    'textures-power-2 none\ndefault-model-extension .bam\nnotify-level-DistributedPondBingoManager warning')
getModelPath().appendDirectory(Filename.fromOsSpecific(os.environ.get('OT_RESOURCES', os.path.join(REPO, 'deploy', 'resources'))))
import otpy.install; otpy.install.install()
from direct.showbase.ShowBase import ShowBase
base = ShowBase()
base.wantBingo = 1
from toontown.toonbase import ToontownGlobals
from toontown.fishing import BingoGlobals, FishGlobals
from toontown.fishing.DistributedPondBingoManager import DistributedPondBingoManager
from toontown.fishing.DistributedPondBingoManagerAI import DistributedPondBingoManagerAI
from toontown.fishing.DistributedFishingPond import DistributedFishingPond

ERRORS = []
SCENE = ['setup']
def err(where):
    ERRORS.append((SCENE[0], where, traceback.format_exc()))

def step(n=20):
    for _ in range(n):
        try:
            taskMgr.step()
        except Exception:
            err('task')

# ---- the client side: one fake client repository per player ------------------------------------------------------------
class Spot:
    def __init__(self, name): self.name = name; self.jar = 0
    def cleanupFishPanel(self): pass
    def hideBootPanel(self): pass
    def setJarAmount(self, n): self.jar = n
    resets = 0
    def resetCastGui(self): Spot.resets += 1
    def setCastGui(self): pass
    def getDoId(self): return id(self)

class Client:
    def __init__(self, avId, ai):
        self.avId, self.ai = avId, ai
        self.cr = types.SimpleNamespace(doId2do={}, openAutoInterests=lambda o: None, closeAutoInterests=lambda o: None, relatedObjectMgr=types.SimpleNamespace(abortAllRequests=lambda: None))
        self.pond = DistributedFishingPond(self.cr)
        self.pond.doId = 5000
        self.pond.setArea(ToontownGlobals.ToontownCentral)
        self.cr.doId2do[5000] = self.pond
        self.spot = Spot('spot-%d' % avId)
        self.pond.setLocalToonSpot(self.spot)
        self.mgr = None

    def generateMgr(self):
        m = DistributedPondBingoManager(self.cr)
        m.doId = self.ai.doId
        client = self
        def sendUpdate(field, args):
            self.ai._sender = client.avId
            try:
                getattr(self.ai, field)(*args)
            except Exception:
                err('AI %s' % field)
        m.sendUpdate = sendUpdate
        base.cr = self.cr
        try:
            m.generate(); m.setPondDoId(5000); m.announceGenerate()
        except Exception:
            err('client generate')
        self.mgr = m
        return m

    def deliver(self, field, args):
        if self.mgr is None: return
        base.cr = self.cr
        try:
            getattr(self.mgr, field)(*args)
        except Exception:
            err('client %s %s' % (field, args))

    def deleteMgr(self):
        if self.mgr is None: return
        base.cr = self.cr
        try:
            self.mgr.disable(); self.mgr.delete()
        except Exception:
            err('client delete')
        self.mgr = None

# localAvatar stub for the tutorial flags the card checks
base.localAvatar = types.SimpleNamespace(bFishBingoMarkTutorialDone=True, bFishBingoTutorialDone=True,
                                         b_setFishBingoMarkTutorialDone=lambda v: None, b_setFishBingoTutorialDone=lambda v: None)

# ---- the AI side ------------------------------------------------------------------------------------------------------
clients = {}
class Air:
    def __init__(self):
        self.doId2do = {}
        self.dclassesByName = {'DistributedPondBingoManagerAI': None}
    def getAvatarIdFromSender(self): return ai._sender
air = Air()
pondAI = types.SimpleNamespace(doId=5000, getArea=lambda: ToontownGlobals.ToontownCentral)
ai = DistributedPondBingoManagerAI.__new__(DistributedPondBingoManagerAI)
DistributedPondBingoManagerAI.__init__(ai, air, pondAI)
ai.doId = 7000; ai._sender = 0
ai.isDeleted = lambda: False
ai.requestDelete = lambda: [c.deleteMgr() for c in clients.values()]
ai.sendUpdateToAvatarId = lambda avId, f, a: clients[avId].deliver(f, a) if avId in clients else None
ai.sendUpdate = lambda f, a: [c.deliver(f, a) for c in list(clients.values())]
class Toon:
    def __init__(self): self.money = 0
    def addMoney(self, n): self.money += n
# fire the AI's timers by hand instead of waiting minutes
PENDING = []
ai._DistributedPondBingoManagerAI__later = lambda s, m: (PENDING.clear(), PENDING.append(m))
def fire():
    if PENDING:
        m = PENDING.pop()
        try: m()
        except Exception: err('AI timer %s' % m.__name__)
        step()

def join(avId):
    c = clients[avId] = Client(avId, ai)
    air.doId2do[avId] = Toon()
    c.generateMgr(); step()
    try: ai.avatarEnter(avId)
    except Exception: err('avatarEnter')
    try: c.pond.showBingoGui()
    except Exception: err('showBingoGui')
    step()
    return c

def leave(avId):
    c = clients[avId]
    try: c.pond.cleanupBingoMgr()           # what the fishing spot does when the toon gets up
    except Exception: err('cleanupBingoMgr')
    try: ai.avatarExit(avId)
    except Exception: err('avatarExit')
    step()

def catch(c, hit=True):
    """Catch a fish that fits a cell (or one that does not), or the boot, and play it like the card's buttons do."""
    g = c.mgr.card.getGame() if c.mgr and c.mgr.card else None
    if not g: return
    cells = [i for i in range(g.getCardSize()) if not g.gameState & (1 << i)]
    if not cells: return
    cell = random.choice(cells)
    try:
        cg = c.mgr.card.cellGuiList[cell]
        fish = (cg.getFishGenus(), cg.getFishSpecies()) if hit else (FishGlobals.BingoBoot if random.random() < .5 else (0, 0))
        c.pond.handleBingoCatch(fish)
        c.mgr.checkForUpdate(cell)
    except Exception:
        err('catch')
    step()

def callBingo(c):
    if not (c.mgr and c.mgr.card): return
    try:
        c.mgr.checkForBingo()
    except Exception:
        err('bingo call')
    step()

def state(c): return c.mgr.state if c.mgr else '-'

random.seed(3)
for night in range(3):
    SCENE[0] = 'night %d: first toon sits' % night
    a = join(1)
    fire()                                   # countdown over: a card
    if night == 0:
        # Regression: a failed server-side win check must not pay out.
        SCENE[0] = 'regression: bingo validation exception fails closed'
        original_check = ai.game.checkForBingo
        before_money = air.doId2do[1].money
        ai.game.checkForBingo = lambda: (_ for _ in ()).throw(RuntimeError('simulated validation failure'))
        ai._sender = 1
        ai.handleBingoCall(ai.cardId)
        assert ai.phase == 'Playing', 'failed bingo validation incorrectly ended the round'
        assert air.doId2do[1].money == before_money, 'failed bingo validation awarded currency'
        ai.game.checkForBingo = original_check

        # Regression: an empty/incomplete card must not accept arbitrary marks.
        SCENE[0] = 'regression: malformed card rejects catch updates'
        original_cells = ai.game.cellList
        before_state = ai.gameState
        ai.game.cellList = []
        ai.cardUpdate(ai.cardId, 0, 0, 0)
        assert ai.gameState == before_state, 'malformed card accepted a catch update'
        ai.game.cellList = original_cells

        # Regression: failed card generation must not publish a broken round.
        SCENE[0] = 'regression: card generation failure retries safely'
        original_game = ai.game
        original_game_state = ai.gameState
        original_phase = ai.phase
        ai.phase = 'WaitCountdown'
        PENDING.clear()
        original_generators = {}
        import toontown.fishing.DistributedPondBingoManagerAI as BingoAI
        for card_class in set(BingoAI.CARD_CLASSES.values()):
            original_generators[card_class] = card_class.generateCard
            card_class.generateCard = lambda self, seed, area: (_ for _ in ()).throw(RuntimeError('simulated card generation failure'))
        ai._DistributedPondBingoManagerAI__startGame()
        assert ai.phase == 'WaitCountdown', 'failed card generation incorrectly started a round'
        assert ai.game is None, 'failed card generation left an invalid game active'
        assert PENDING, 'failed card generation did not schedule a retry'
        for card_class, generator in original_generators.items():
            card_class.generateCard = generator
        ai.game = original_game
        ai.gameState = original_game_state
        ai.phase = original_phase
        PENDING.clear()

    SCENE[0] = 'night %d: playing, catches and boots' % night
    for i in range(6): catch(a, hit=(i % 3 != 2))
    SCENE[0] = 'night %d: second toon joins mid-game' % night
    b = join(2)
    for i in range(30):
        catch(a); catch(b)
        if a.mgr and a.mgr.card and a.mgr.card.getGame() and a.mgr.card.checkForBingo(): break
    SCENE[0] = 'night %d: bingo call' % night
    callBingo(a)
    print('night', night, 'after bingo:', state(a), state(b), 'beans', air.doId2do[1].money, air.doId2do[2].money)
    fire()                                   # reward over: next countdown
    fire()                                   # next game
    SCENE[0] = 'night %d: time runs out' % night
    catch(b)
    fire()                                   # time up: game over
    fire(); fire()                           # and another game
    SCENE[0] = 'night %d: a toon gets up mid-game, sits again' % night
    leave(2); b = join(2); catch(b)
    SCENE[0] = 'night %d: toon leaves during the countdown' % night
    fire(); fire(); leave(1); a = join(1)
    SCENE[0] = 'night %d: bingo night ends' % night
    try: ai.closeForTheNight()
    except Exception: err('closeForTheNight')
    step()
    ai.avatarEnter(99)
    assert 99 not in ai.members, 'closed Bingo manager accepted a new player'
    ai.requestDelete()
    step()
    print('night', night, 'closed:', state(a), state(b))
    clients.clear()
    ai.members = {}; ai.phase = 'Idle'

SCENE[0] = 'blockout super jackpot'
import toontown.fishing.DistributedPondBingoManagerAI as M
M.CARD_WEIGHTS = ((BingoGlobals.BLOCKOUT_CARD, 1),)
ai.superJackpot = 2500
a = join(1); fire()
print('blockout card:', a.mgr.typeId == BingoGlobals.BLOCKOUT_CARD, 'card shows jackpot', a.mgr.jackpot)
for i in range(40):
    catch(a)
    if a.mgr.card.getGame() and a.mgr.card.checkForBingo(): break
callBingo(a)
print('blockout won: beans', air.doId2do[1].money, 'super jackpot reset to', ai.superJackpot, 'jar', a.spot.jar)
ai.closeForTheNight(); step(); ai.requestDelete(); step()
print('fishing buttons restored on close:', Spot.resets, 'times')
clients.clear(); ai.members = {}; ai.phase = 'Idle'

SCENE[0] = 'leaving the zone while bingo runs'
a = join(1); fire()
try:
    a.pond.disable(); a.pond.delete()
except Exception: err('pond delete')
a.deleteMgr(); step()

print('\n%d errors' % len(ERRORS))
seen = set()
for scene, where, tb in ERRORS:
    key = tb.strip().splitlines()[-1] + where
    if key in seen: continue
    seen.add(key)
    print('=' * 70, '\n[%s] %s\n%s' % (scene, where, tb))

print('\n#### DISTINCT')
first = {}
for scene, where, tb in ERRORS:
    lines = tb.strip().splitlines()
    loc = [l.strip() for l in lines if 'toontown/fishing' in l]
    key = (lines[-1], loc[-1] if loc else '')
    first.setdefault(key, [scene, where, 0])[2] += 1
for (msg, loc), (scene, where, n) in first.items():
    print('%3dx  %s\n      at %s\n      first: [%s] %s' % (n, msg, loc, scene, where))
sys.exit(1 if ERRORS else 0)
