"""Actual screenshot regression + adversarial synthetic OCR row tests."""
import argparse
from pathlib import Path
import unittest
from ocr_guard import Box,notification_action,dialog_action,observed_action,parse_tsv,stable_action,dialog_body_bounds

def line(text,x,y,w,h=12): return [Box(text,x,y,w,h)]

class Guard(unittest.TestCase):
    def popup(self):return [line('Actualización de AyusOS TESTING disponible',928,35,321,15),
                            line('Corrección de impresión. Abre Actualizar para',929,56,313,15),
                            line('revisarla.',929,78,54),line('Actualizar',1179,110,55,9)]
    def dialog(self):return [line('AyusOS · Actualizaciones TESTING',420,120,350),
                            line('Corrección de impresión HP y descubrimiento de impresoras en red.',410,162,400),
                            line('Se preparará una nueva generación; tu equipo',410,188,380),
                            line('no se reiniciará automáticamente. La anterior seguirá disponible.',410,211,420),
                            [Box('Más',565,265,24,12),Box('tarde',595,265,38,12),Box('Actualizar',716,265,64,12)]]
    def test_actual_screenshot(self):
        if self.screenshot is None:self.skipTest("Original PNG kept in private verified evidence; exact TSV regression runs separately")
        a=observed_action(self.screenshot,'xfce4-notifyd','Actualizar');self.assertEqual(a.center,(1206,114));self.assertEqual(a.text,'Actualizar')
    def test_actual_native_dialog_both_buttons(self):
        if self.dialog_screenshot is None:self.skipTest('Original dialog PNG retained privately')
        self.assertEqual(observed_action(self.dialog_screenshot,'zenity','Actualizar').center,(775,460))
        self.assertEqual(observed_action(self.dialog_screenshot,'zenity','Más tarde').center,(505,460))
    def test_body_crop_empty_or_wrong(self):
        for body in ('','Se reiniciará automáticamente. La anterior no seguirá disponible.','Corrección de impresión HP y descubrimiento de impresoras en red. Se preparará una nueva generación; tu equipo NO se reiniciará automáticamente.'):
            with self.assertRaises(ValueError):dialog_action(self.dialog(),'Actualizar',body_text=body)
    def test_crop_wrong_title_geometry(self):
        d=self.dialog();d[0]=line('AyusOS · Actualizaciones TESTING',420,260,350)
        with self.assertRaises(ValueError):dialog_body_bounds(d,1280,800)
    def test_duplicate_dialog_title(self):
        d=self.dialog()+[line('AyusOS · Actualizaciones TESTING',40,70,350)]
        with self.assertRaises(ValueError):dialog_action(d,'Actualizar')
    def test_fresh_coordinates(self):
        a=Box('Actualizar',738,455,74,11);b=Box('Actualizar',736,456,75,11)
        self.assertEqual(stable_action(a,b),b.center)
        with self.assertRaises(ValueError):stable_action(a,Box('Actualizar',770,455,74,11))
    def test_exact_prior_native_ocr_rows(self):
        groups=parse_tsv(Path(__file__).with_name("prior-notification.tsv").read_text());a=notification_action(groups,"Actualizar");self.assertEqual(a.center,(1206,114));self.assertEqual(a.text,"Actualizar")
    def test_body_mention_is_not_button(self):
        with self.assertRaises(ValueError):notification_action(self.popup()[:-1],'Actualizar')
    def test_wrong_popup(self):
        p=self.popup();p[0]=line('Otra actualización disponible',928,35,321,15)
        with self.assertRaises(ValueError):notification_action(p,'Actualizar')
    def test_ambiguous_action(self):
        with self.assertRaises(ValueError):notification_action(self.popup()+[line('Actualizar',1000,109,55,9)],'Actualizar')
    def test_action_outside(self):
        p=self.popup();p[-1]=line('Actualizar',500,600,55,9)
        with self.assertRaises(ValueError):notification_action(p,'Actualizar')
    def test_wrong_title_body_position(self):
        p=self.popup();p[1]=line('Corrección de impresión. Abre Actualizar para',500,56,313,15)
        with self.assertRaises(ValueError):notification_action(p,'Actualizar')
    def test_dialog_both_buttons_split(self):
        d=self.dialog();self.assertEqual(dialog_action(d,'Actualizar').center,(748,271));self.assertEqual(dialog_action(d,'Más tarde').center,(599,271))
    def test_dialog_wrong_context(self):
        d=self.dialog();d[2]=line('Se ejecutará otra operación.',410,188,380)
        with self.assertRaises(ValueError):dialog_action(d,'Actualizar')
    def test_dialog_ambiguous_button(self):
        with self.assertRaises(ValueError):dialog_action(self.dialog()+[line('Actualizar',900,265,64)],'Actualizar')
    def test_dialog_actions_not_same_row(self):
        d=self.dialog();d[-1][-1]=Box('Actualizar',716,465,64,12)
        with self.assertRaises(ValueError):dialog_action(d,'Actualizar')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('screenshot',type=Path,nargs='?');p.add_argument('--dialog-screenshot',type=Path);a=p.parse_args();Guard.screenshot=a.screenshot;Guard.dialog_screenshot=a.dialog_screenshot;unittest.main(argv=['test_ocr_guard'],verbosity=2)
