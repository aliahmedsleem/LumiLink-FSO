import os
import tempfile
import unittest
import numpy as np
from fastapi.testclient import TestClient
from lumilink.engine import LinkConfig, simulate, hamming_encode, hamming_decode, link_budget
from lumilink.main import app


class EngineTests(unittest.TestCase):
    def test_single_bit_correction_all_codeword_positions(self):
        source = np.array([1,0,1,1], dtype=np.uint8)
        for i in range(7):
            encoded = hamming_encode(source)
            encoded[i] ^= 1
            decoded, syndromes = hamming_decode(encoded)
            np.testing.assert_array_equal(decoded, source)
            self.assertEqual(syndromes,1)

    def test_reproducible(self):
        c = LinkConfig(fading='gamma-gamma',distance_m=1200,seed=15)
        self.assertEqual(simulate(c),simulate(c))

    def test_clear_noiseless_approximation(self):
        r=simulate(LinkConfig(fading='none',noise_nw=.0001,distance_m=1,payload='hello 🌍'))
        self.assertTrue(r['metrics']['payload_match'])
        self.assertEqual(r['metrics']['payload_ber'],0)
        self.assertEqual(r['received_preview'],'hello 🌍')

    def test_distance_reduces_nominal_power(self):
        self.assertGreater(link_budget(LinkConfig(distance_m=50))[3],link_budget(LinkConfig(distance_m=500))[3])

    def test_high_noise_is_not_perfect(self):
        r=simulate(LinkConfig(noise_nw=100000,distance_m=5000,coding='none'))
        self.assertGreater(r['metrics']['payload_ber'],.3)
        self.assertLess(r['metrics']['payload_ber'],.7)

    def test_uncoded_denominator(self):
        m=simulate(LinkConfig(coding='none'))['metrics']
        self.assertEqual(m['payload_bits'],m['channel_bits'])
        self.assertLess(m['effective_code_rate'],1)

    def test_fading_models(self):
        for mode in ['lognormal','gamma-gamma','none']:
            r=simulate(LinkConfig(fading=mode,cn2=1e-13))
            self.assertGreaterEqual(r['metrics']['scintillation_index'],0)
            self.assertTrue(np.isfinite(r['metrics']['snr_db']))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.old=os.environ.get('LUMILINK_DB')
        os.environ['LUMILINK_DB']=self.temp.name+'/experiments.sqlite3'
        self.client=TestClient(app)

    def tearDown(self):
        self.client.close()
        if self.old is None: os.environ.pop('LUMILINK_DB',None)
        else: os.environ['LUMILINK_DB']=self.old
        self.temp.cleanup()

    def test_health_and_ui(self):
        self.assertEqual(self.client.get('/api/health').json()['status'],'ready')
        self.assertIn('Transmission lab',self.client.get('/').text)
        self.assertEqual(self.client.get('/assets/style.css').status_code,200)

    def test_save_export_delete(self):
        res=self.client.post('/api/simulate',json={'payload':'hello'})
        self.assertEqual(res.status_code,200,res.text)
        r=res.json()
        run_id=r['id']
        self.assertEqual(len(self.client.get('/api/experiments').json()),1)
        self.assertEqual(self.client.get('/api/experiments/'+run_id).json(),r)
        self.assertIn('attachment',self.client.get('/api/experiments/'+run_id+'/export?format=csv').headers['content-disposition'])
        self.assertEqual(self.client.delete('/api/experiments/'+run_id).status_code,204)
        self.assertEqual(self.client.get('/api/experiments/'+run_id).status_code,404)

    def test_invalid_model(self):
        self.assertEqual(self.client.post('/api/simulate',json={'distance_m':-1}).status_code,422)

    def test_sweep(self):
        data={'config':{},'axis':'distance_m','values':[50,500]}
        r=self.client.post('/api/sweep',json=data)
        self.assertEqual(r.status_code,200,r.text)
        first,last=r.json()['rows']
        self.assertGreater(first['nominal_on_power_nw'],last['nominal_on_power_nw'])
        data['values']=[-5,100]
        self.assertEqual(self.client.post('/api/sweep',json=data).status_code,422)

    def test_capture(self):
        seq='tx_bit,rx_voltage\n'+'0,0.1\n1,0.9\n'*4+'0,0.1\n1,0.9\n1,0.2\n0,0.1\n'
        r=self.client.post('/api/hardware/analyze',json={'csv_text':seq,'calibration_bits':8})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['source'],'imported-capture')
        self.assertEqual(r.json()['metrics']['payload_ber'],.25)

    def test_invalid_capture(self):
        r=self.client.post('/api/hardware/analyze',json={'csv_text':'wrong,columns\n1,2'})
        self.assertEqual(r.status_code,422)

    def test_serial_discovery(self):
        r=self.client.get('/api/hardware/ports')
        self.assertEqual(r.status_code,200)
        self.assertIn('ports',r.json())

if __name__=='__main__':
    unittest.main()
