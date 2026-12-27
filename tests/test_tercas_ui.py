"""Regression tests using the actual Streamlit entry point and unmodified engine."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
import zipfile
import streamlit as st
from docx import Document
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tercas_runtime.zip')]
from tercas import catalog, engine
from tercas.project import default_project, import_project_json
from tercas.reports import project_json, report_json
from tercas_ui import (default_load_ui, import_ui_json, parse_decimal, project_for_profile,
                       project_ui_json, summarize_result)
from streamlit.testing.v1 import AppTest


class DecimalAndJsonTests(unittest.TestCase):
    def test_numeric_parser(self):
        for text, expected in [('1,25',1.25),('1.25',1.25),('-0,47',-.47),(',5',.5),('1,2e-3',.0012),(' 25 ',25.)]:
            self.assertEqual(parse_decimal(text), expected)
        for text in ['1.234,56','1,234.56','12a','NaN','inf','1e999','1,','', '1 000']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_decimal(text)
        self.assertIsNone(parse_decimal('',optional=True))
        with self.assertRaises(ValueError): parse_decimal('0,0001',minimum=.001)
        with self.assertRaises(ValueError): parse_decimal('1,1',maximum=1)

    def test_json_legacy_and_area_extension(self):
        p=default_project(); p['loads']['q_kNm']=1.633
        ui=default_load_ui(); ui.update(entry='area',main=1.8,separate=True,live=2.3,wind=1.4)
        encoded=project_ui_json(p,ui)
        loaded,state=import_ui_json(encoded.encode())
        self.assertEqual(p,loaded); self.assertEqual(state,ui)
        self.assertIsInstance(json.loads(encoded)['loads']['q_kNm'],float)
        self.assertEqual(json.loads(encoded)['interface_acoes']['main'],1.8)
        old=project_json(p)
        self.assertEqual(import_project_json(old),p)
        self.assertEqual(import_ui_json(old),(p,default_load_ui()))
        bad=json.loads(encoded); bad['interface_acoes']['main']=0
        with self.assertRaises(ValueError): import_ui_json(json.dumps(bad))
        bad=json.loads(encoded); bad['unrecognized']=3
        with self.assertRaises(ValueError): import_ui_json(json.dumps(bad))

    def test_full_catalog_same_engine(self):
        p=default_project(); counts=Counter(); ids=set()
        for e in catalog.options():
            result=engine.calculate(project_for_profile(p,e,reset_section_fields=True))
            summary=summarize_result(e,result)
            self.assertEqual(summary['status'],result['overall_status'])
            self.assertEqual(summary['mass'],result['section']['mass'])
            self.assertEqual(summary['utilization'],(result['governing'] or {}).get('utilization'))
            self.assertNotIn('memory',summary); self.assertNotIn('diagrams',summary)
            counts[e['profile']['family']]+=1; ids.add(e['id'])
        self.assertEqual(counts,{'U':127,'Ue':131}); self.assertEqual(len(ids),258)


class StreamlitRegression(unittest.TestCase):
    def setUp(self):
        self.at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()
        self.ok()

    def ok(self): self.assertFalse(self.at.exception,repr(self.at.exception))
    def key(self,name): return f"input_{self.at.session_state['revision']}_{name}"
    def tx(self,name,value):
        self.at.text_input(key=self.key(name)).set_value(value).run(); self.ok()
    def seg(self,name,value):
        next(x for x in self.at.get('segmented_control') if x.key==self.key(name)).set_value(value).run(); self.ok()
    def checkbox(self,name,value):
        self.at.checkbox(key=self.key(name)).set_value(value).run(); self.ok()
    def char(self,name,value):
        self.tx(f"characteristic_{self.at.session_state['load_ui']['epoch']}_{name}",value)
    def click(self,name):
        self.at.button(key=name).click().run(timeout=120); self.ok()
    def change_profile(self,index):
        self.at.selectbox(key=self.key('catalog_profile')).select_index(index).run(); self.ok()
    def load_state(self): return deepcopy(self.at.session_state['project']['loads'])
    def area(self):
        self.seg('characteristic_entry','area'); self.tx('tributary_main','1,8')
        self.checkbox('other_tributary_bases',True)
        self.tx('tributary_live','2,3'); self.tx('tributary_wind','1,4')
        fields=['g_metal_kNm','g_roof_kNm','q_kNm','wind_down_kNm','wind_up_kNm']
        for name,value in zip(fields,['0,12','0,35','0,71','0,45','0,86']): self.char(name,value)
        for f,n in zip(fields,[.216,.63,1.633,.63,1.204]): self.assertAlmostEqual(self.load_state()[f],n)
        self.tx('loads_psi1_q','0,65'); self.tx('loads_point_kN','0,4')

    def test_area_calculate_switch_and_preserve(self):
        # Exact user sequence with main gravity, Q, pressure and suction widths independently set.
        self.area(); before=self.load_state(); ui=deepcopy(self.at.session_state['load_ui'])
        self.tx('member_L_m','6.50'); self.assertEqual(self.at.text_input(key=self.key('member_L_m')).value,'6,50')
        self.click('calculate'); self.assertIsNotNone(self.at.session_state['result'])
        self.change_profile(4)
        self.assertEqual(self.load_state(),before); self.assertEqual(self.at.session_state['load_ui'],ui)
        self.assertIsNone(self.at.session_state['result'])
        self.assertEqual(self.at.text_input(key=self.key('tributary_main')).value,'1,800')
        self.assertEqual(self.at.text_input(key=self.key('tributary_live')).value,'2,300')
        self.assertEqual(self.at.text_input(key=self.key('tributary_wind')).value,'1,400')
        self.click('calculate'); self.assertEqual(self.at.session_state['result']['project']['loads'],before)
        self.change_profile(130); self.click('calculate'); self.assertEqual(self.load_state(),before)
        self.seg('characteristic_entry','linear'); self.assertEqual(self.load_state(),before)
        self.seg('characteristic_entry','area'); self.assertEqual(self.load_state(),before)
        self.tx('tributary_wind','2,0'); loads=self.load_state()
        self.assertAlmostEqual(loads['wind_down_kNm'],.90); self.assertAlmostEqual(loads['wind_up_kNm'],1.72)
        self.assertEqual(loads['q_kNm'],before['q_kNm']); self.assertEqual(loads['g_roof_kNm'],before['g_roof_kNm'])
        self.checkbox('other_tributary_bases',False); self.assertAlmostEqual(self.load_state()['q_kNm'],.71*1.8)
        self.checkbox('other_tributary_bases',True); self.assertAlmostEqual(self.load_state()['q_kNm'],.71*2.3)
        self.assertAlmostEqual(self.load_state()['wind_up_kNm'],1.72)

    def test_design_signed_and_profile_specific_reset(self):
        self.seg('load_mode','design')
        self.tx('loads_qd_normal_kNm','-1,25'); self.tx('loads_qd_parallel_kNm','0,23')
        self.tx('loads_qs_normal_kNm','-0,75'); self.tx('loads_qs_parallel_kNm','0,12')
        self.tx('loads_nsd_kN','-1,50'); self.tx('loads_nser_kN','-1,00')
        self.tx('tension_an0_mm2','600,00'); self.tx('tension_an_mm2','500,00'); self.tx('tension_ct','0,95')
        self.tx('member_ndist_kN','9,50'); before=self.load_state()
        self.click('calculate'); self.change_profile(99)
        self.assertEqual(self.load_state(),before)
        self.assertEqual(self.at.session_state['project']['tension'],{'an0_mm2':None,'an_mm2':None,'ct':None})
        self.assertIsNone(self.at.session_state['project']['member']['ndist_kN'])
        self.click('calculate'); self.assertEqual(self.at.session_state['result']['project']['loads'],before)

    def test_invalid_entry_blocks_and_does_not_show_stale_downloads(self):
        self.click('calculate'); self.assertIsNotNone(self.at.session_state['result'])
        self.tx('member_L_m','1.000,00')
        self.assertTrue(self.at.button(key='calculate').disabled)
        self.assertTrue(self.at.button(key='calculate_batch').disabled)
        self.assertTrue(any('Corrija' in x.value for x in self.at.warning))
        self.assertEqual(self.at.session_state['project']['member']['L_m'],6.0)
        self.change_profile(4)
        self.assertTrue(self.at.button(key='calculate').disabled)
        self.assertEqual(self.at.text_input(key=self.key('member_L_m')).value,'1.000,00')
        self.tx('member_L_m','6,75'); self.assertFalse(self.at.button(key='calculate').disabled)
        self.click('calculate'); self.tx('member_L_m','6,80'); self.assertTrue(any('alteradas' in x.value for x in self.at.warning))
        self.tx('member_L_m','6,75')
        self.click('calculate'); self.assertEqual(self.at.session_state['result']['project']['member']['L_m'],6.75)
        self.tx('member_ndist_kN','4,5'); self.tx('member_ndist_kN',''); self.assertIsNone(self.at.session_state['project']['member']['ndist_kN'])

    def test_optional_converter_rejects_invalid_result(self):
        self.seg('load_mode','design')
        self.tx('loads_qd_normal_kNm','1,25')
        self.click('calculate')
        before=self.load_state()
        initial_result=deepcopy(self.at.session_state['result']['project'])
        def enter(key, value):
            self.at.text_input(key=key).set_value(value).run(); self.ok()
        def result():
            return [m.value for m in self.at.metric if m.label=='Carga linear correspondente']
        def check_unchanged():
            self.assertEqual(self.load_state(),before)
            self.assertEqual(self.at.session_state['result']['project'],initial_result)
            self.assertFalse(self.at.button(key='calculate').disabled)
            self.assertFalse(self.at.button(key='calculate_batch').disabled)
            self.assertTrue(any(e.proto.label=='Memória Word' for e in self.at.get('download_button')))
        def check_invalid():
            self.assertEqual(result(),[])
            self.assertFalse(any('Transfira esse valor' in e.value for e in self.at.caption))
            self.assertTrue(self.at.error)
            check_unchanged()
        enter('converter_surface_decimal','0,8')
        enter('converter_width_decimal','1,5')
        self.assertEqual(result(),['1,2000 kN/m'])
        check_unchanged()
        enter('converter_surface_decimal','1.234,56')
        check_invalid()
        enter('converter_surface_decimal','0,8')
        enter('converter_width_decimal','abc')
        check_invalid()
        enter('converter_width_decimal','0')
        self.assertEqual(result(),['0,0000 kN/m'])
        check_unchanged()
        enter('converter_surface_decimal','1e308')
        enter('converter_width_decimal','2')
        check_invalid()
        enter('converter_surface_decimal','0,8')
        enter('converter_width_decimal','1,5')
        self.assertEqual(result(),['1,2000 kN/m'])
        check_unchanged()

    def test_shared_wind_preserves_latest_edit_in_wall_modes(self):
        self.seg('member_element_type','wall_girt')
        self.seg('characteristic_entry','area'); self.tx('tributary_main','2,0')
        self.char('wind_down_kNm','0,31'); self.assertAlmostEqual(self.load_state()['wind_down_kNm'],.62)
        self.seg('load_mode','design')
        def design_wind(value):
            key=next(w.key for w in self.at.text_input if w.label=='Pressão Wk (kN/m)')
            self.at.text_input(key=key).set_value(value).run(); self.ok()
        design_wind('0,40'); self.seg('load_mode','characteristic')
        self.assertEqual(self.at.session_state['load_ui']['entry'],'area')
        self.assertAlmostEqual(self.load_state()['wind_down_kNm'],.40)
        self.char('wind_down_kNm','0,45'); self.seg('load_mode','design')
        self.assertAlmostEqual(self.load_state()['wind_down_kNm'],.90)
        design_wind('0,52'); self.seg('load_mode','characteristic')
        self.assertAlmostEqual(self.load_state()['wind_down_kNm'],.52)

    def test_filter_family_and_dimensions(self):
        self.at.multiselect(key='batch_heights').set_value([200.0]).run(); self.ok()
        self.at.multiselect(key='batch_thicknesses').set_value([2.0]).run(); self.ok()
        self.click('calculate_batch')
        rows=self.at.session_state['batch_rows']; self.assertEqual(len(rows),4)
        for row in rows:
            p=catalog.entry_by_id(row['id'])['profile']; self.assertEqual((p['family'],p['h_mm'],p['t_mm']),('Ue',200.,2.))
        self.at.multiselect(key='batch_families').set_value(['U']).run(); self.ok()
        self.assertTrue(any('Recalcule o lote' in x.value for x in self.at.warning))
        self.at.multiselect(key='batch_heights').set_value([]).run(); self.ok()
        self.at.multiselect(key='batch_thicknesses').set_value([]).run(); self.ok()
        self.click('calculate_batch'); self.assertEqual(len(self.at.session_state['batch_rows']),127)

    def test_batch_all_ue_transfer_and_stale(self):
        self.area(); before=self.load_state()
        delivered={}; original=st.download_button
        def capture(label, data, *args, **kwargs):
            delivered[label]=data
            return original(label,data,*args,**kwargs)
        with patch('streamlit.download_button',side_effect=capture):
            self.click('calculate_batch')
            self.assertNotIn('Memória Word',delivered); self.assertNotIn('Memória HTML',delivered)
            self.assertNotIn('Resultado JSON',delivered)
            rows=self.at.session_state['batch_rows']; self.assertEqual(len(rows),131)
            self.assertTrue(all(row['status']!='error' for row in rows)); self.assertTrue(all('memory' not in row for row in rows))
            self.assertIsNone(self.at.session_state['result']) # batch alone did not generate a single report
            target=next(row for row in rows if row['id']=='ue_200_80_30_2')
            data_table=next(d for d in self.at.dataframe if d.key and d.key.startswith('batch_summary_'))
            row_index=data_table.value['Perfil'].tolist().index(target['label'])
            self.at.session_state[data_table.key]={'selection':{'rows':[row_index],'columns':[],'cells':[]}}
            self.at.run(); self.ok()
            self.assertEqual(self.at.selectbox(key='batch_selected_profile').value,target['id'])
            self.click('open_batch_profile')
        self.assertEqual(self.at.session_state['main_tabs'],'4 · Resultados')
        result=self.at.session_state['result']; self.assertEqual(result['project']['loads'],before)
        self.assertEqual(summarize_result(catalog.entry_by_id(target['id']), result),target)
        self.assertEqual(json.loads(delivered['Resultado JSON'])['project']['loads'],before)
        self.assertEqual(json.loads(delivered['Resultado JSON'])['project']['profile'],result['project']['profile'])
        decoded,state=import_ui_json(delivered['Salvar entradas JSON'])
        self.assertEqual(decoded['loads'],before); self.assertEqual(state['entry'],'area'); self.assertEqual(state['main'],1.8)
        self.assertEqual(decoded['profile'],result['project']['profile'])
        self.assertEqual(import_project_json(delivered['Salvar JSON compatível']),decoded)
        with zipfile.ZipFile(BytesIO(delivered['Memória Word'])) as archive:
            self.assertIsNone(archive.testzip()); self.assertIn('word/document.xml',archive.namelist())
        document=Document(BytesIO(delivered['Memória Word'])); self.assertGreater(len(document.paragraphs),0)
        self.assertIn('<html',delivered['Memória HTML'].lower())
        buttons=[el.proto.label for el in self.at.get('download_button')]; self.assertIn('Memória Word',buttons); self.assertIn('Resultado JSON',buttons); self.assertIn('Salvar entradas JSON',buttons)
        self.tx('member_L_m','5,75'); self.assertTrue(any('Recalcule o lote' in x.value for x in self.at.warning))
        self.assertFalse(any(x.key=='open_batch_profile' for x in self.at.button))
        self.click('new_project'); self.assertEqual(self.at.session_state['load_ui']['entry'],'linear'); self.assertIsNone(self.at.session_state['batch_rows'])
        self.at.file_uploader(key='project_upload').set_value(('area.json',delivered['Salvar entradas JSON'].encode(),'application/json')).run(); self.ok()
        self.click('import_project'); self.assertEqual(self.load_state(),before)
        self.assertEqual(self.at.session_state['load_ui']['entry'],'area')
        self.assertEqual(self.at.text_input(key=self.key('tributary_main')).value,'1,800')
        self.assertEqual(self.at.text_input(key=self.key('tributary_live')).value,'2,300')
        self.assertEqual(self.at.text_input(key=self.key('tributary_wind')).value,'1,400')
        self.assertEqual(self.at.session_state['project']['profile'],decoded['profile'])
        self.click('calculate'); self.assertEqual(self.at.session_state['result']['project']['loads'],before)


if __name__=='__main__': unittest.main()
