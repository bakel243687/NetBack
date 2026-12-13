import unittest
from unittest.mock import Mock,patch
from netback.appearance import DARK,LIGHT,apply_theme

def luminance(hex_color):
    def channel(i):
        x=int(hex_color[i:i+2],16)/255
        return x/12.92 if x<=0.04045 else ((x+.055)/1.055)**2.4
    return sum(channel(i)*w for i,w in [(1,.2126),(3,.7152),(5,.0722)])

class Appearance(unittest.TestCase):
    def test_contrast(self):
        for p in [DARK,LIGHT]:
            for a,b in [('ink','paper'),('ink','control'),('accent','base'),('accent','tint'),('muted','control'),('on_action','action')]:
                lo,hi=sorted([luminance(p[a]),luminance(p[b])])
                self.assertGreaterEqual((hi+.05)/(lo+.05),4.5)

    def test_theme_cycle(self):
        app=Mock()
        app.style.element_names.return_value=()
        app._tiles={}
        with patch('netback.appearance.tk.PhotoImage'):
            for dark in (False,True,False):
                app.dark=dark
                apply_theme(app)
                self.assertEqual(app.root.configure.call_args.kwargs['bg'],'#000000' if dark else LIGHT['base'])
                self.assertEqual(app.details.configure.call_args.kwargs['bg'],(DARK if dark else LIGHT)['paper'])
