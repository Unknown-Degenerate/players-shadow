import unittest
from unittest.mock import Mock
from shadow.adapter import ACTION_MAP, MOVES, NUM_ACTIONS, WORKER_VECTOR_SIZE, dispatch_movement, movement_command

class ShadowAdapterTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(list(ACTION_MAP.values())[:13], ['UP','DOWN','LEFT','RIGHT','WAIT','DESCEND','PICKUP','PEE','OPEN_INV','CANCEL','USE_ITEM','EQUIP_BEST','DROP_WORST_ARMOR'])
        self.assertEqual(NUM_ACTIONS,17)
        self.assertEqual(WORKER_VECTOR_SIZE,52)
        self.assertEqual(len(set(MOVES.values())),8)
    def test_diagonal_dispatch(self):
        for action,key,delta in [(13,'y',(-1,-1)),(14,'u',(1,-1)),(15,'b',(-1,1)),(16,'n',(1,1))]:
            with self.subTest(action=action):
                c=Mock()
                self.assertIsNone(movement_command(action,'GAMEPLAY'))
                self.assertEqual(movement_command(action,'GAMEPLAY',diagonal_profile_verified=True),(key,delta))
                self.assertTrue(dispatch_movement(c,action,'GAMEPLAY',diagonal_profile_verified=True))
                c.send_key.assert_called_once_with(key)
    def test_screen_guard(self):
        for screen in ['INVENTORY','MODAL','UNKNOWN','DEATH','YES_NO_PROMPT','PRESS_ANY_KEY',None]:
            for action in MOVES:
                c=Mock()
                self.assertFalse(dispatch_movement(c,action,screen,diagonal_profile_verified=True))
                c.send_key.assert_not_called()
    def test_invalid_and_unverified(self):
        c=Mock()
        for action in [-1,17,True,'13']:
            with self.assertRaises(ValueError): dispatch_movement(c,action,'GAMEPLAY')
        for action in range(13,17):
            self.assertFalse(dispatch_movement(c,action,'GAMEPLAY'))
        c.send_key.assert_not_called()
