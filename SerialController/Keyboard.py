#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import configparser
import os

from pynput.keyboard import Key, Listener
from logging import getLogger, DEBUG, NullHandler

from Commands.Keys import Button, Direction, Hat


# import logging


# This handles keyboard interactions
class Keyboard:
    def __init__(self):
        self._logger = getLogger(__name__)
        self._logger.addHandler(NullHandler())
        self._logger.setLevel(DEBUG)
        self._logger.propagate = True

        self.listener = Listener(
            on_press=self.on_press,
            on_release=self.on_release)

    def listen(self):
        self.listener.start()
        self._logger.debug('Keyboard control start')

    def stop(self):
        self.listener.stop()
        self._logger.debug('Keyboard control stop')

    def on_press(self, key):
        try:
            print('alphanumeric key {0} pressed'.format(key.char))
        except AttributeError:
            print('special key {0} pressed'.format(key))

    def on_release(self, key):
        print('{0} released'.format(key))


# This regards a keyboard inputs as Switch controller
class SwitchKeyboardController(Keyboard):
    SETTING_PATH = os.path.join(os.path.dirname(__file__), "settings.ini")

    def __init__(self, keyPress):
        super(SwitchKeyboardController, self).__init__()

        self._logger = getLogger(__name__)
        self._logger.addHandler(NullHandler())
        self._logger.setLevel(DEBUG)
        self._logger.propagate = True

        self.to_use = Button.A
        self.setting = configparser.ConfigParser()
        self.setting.optionxform = str

        self._logger.debug('Loading Keyboard control key-map setting')
        if os.path.isfile(self.SETTING_PATH):
            self.setting.read(self.SETTING_PATH, encoding='utf-8')
        self.key = keyPress
        self.holding = []
        self.holdingDir = []
        self.holdingHatDir = []
        self.key_map_B = self._load_key_section("KeyMap-Button")
        self.key_map_D = self._load_key_section("KeyMap-Direction")
        self.key_map_H = self._load_key_section("KeyMap-Hat")
        self.key_map = {**self.key_map_B, **self.key_map_D, **self.key_map_H}
        # self._logger.debug(self.key_map)

        self._logger.debug('Initialization finished')

    _DIRECTION_MAP = {
        "Direction.UP": Direction.UP,
        "Direction.RIGHT": Direction.RIGHT,
        "Direction.DOWN": Direction.DOWN,
        "Direction.LEFT": Direction.LEFT,
        "Direction.UP_RIGHT": Direction.UP_RIGHT,
        "Direction.DOWN_RIGHT": Direction.DOWN_RIGHT,
        "Direction.DOWN_LEFT": Direction.DOWN_LEFT,
        "Direction.UP_LEFT": Direction.UP_LEFT,
        "Direction.R_UP": Direction.R_UP,
        "Direction.R_RIGHT": Direction.R_RIGHT,
        "Direction.R_DOWN": Direction.R_DOWN,
        "Direction.R_LEFT": Direction.R_LEFT,
        "Direction.R_UP_RIGHT": Direction.R_UP_RIGHT,
        "Direction.R_DOWN_RIGHT": Direction.R_DOWN_RIGHT,
        "Direction.R_DOWN_LEFT": Direction.R_DOWN_LEFT,
        "Direction.R_UP_LEFT": Direction.R_UP_LEFT,
    }

    def _parse_target(self, target_str: str):
        if target_str.startswith("Button."):
            return Button.__members__.get(target_str[7:])
        if target_str.startswith("Hat."):
            return Hat.__members__.get(target_str[4:])
        if target_str.startswith("Direction."):
            return self._DIRECTION_MAP.get(target_str)
        self._logger.warning(f"Unknown key target in settings.ini: {target_str}")
        return None

    def _parse_key_value(self, raw: str):
        if len(raw) == 1:
            return raw
        if raw.isdigit():
            return int(raw)
        if raw.startswith("Key."):
            member = Key.__members__.get(raw[4:])
            if member is not None:
                return member
        self._logger.warning(f"Invalid key value in settings.ini: {raw}")
        return None

    def _load_key_section(self, section: str) -> dict:
        result = {}
        if not self.setting.has_section(section):
            return result
        for target_str, raw_key in self.setting.items(section):
            parsed_key = self._parse_key_value(raw_key)
            parsed_target = self._parse_target(target_str)
            if parsed_key is not None and parsed_target is not None:
                result[parsed_key] = parsed_target
        return result

    def on_press(self, key):
        # for debug (show row key data)
        # super().on_press(key)

        if key is None:
            print('unknown key has input')
            self._logger.warning('Unknown key has input')

        # self._logger.debug(f"key type is {type(key)}")
        # self._logger.debug(f"key  is '{type(key)}'")
        # self._logger.debug(f"holding is {self.holding}")

        try:
            _k = key.char
            key_type = (type(self.key_map[_k]))
        except AttributeError:
            try:
                _k = key
                key_type = (type(self.key_map[_k]))
            except KeyError:
                return
        except Exception as e:
            self._logger.error("Key has not recognized")
            self._logger.error(type(e))
            self._logger.error(e)
            _k = None
            key_type = None

        try:
            # self._logger.debug(self.holding)
            if key_type is type(Button.A):
                # self._logger.debug("Button pushed")
                if _k in self.holding:
                    return
                for k in self.key_map.keys():
                    if _k == k:
                        self.key.input(self.key_map[_k])
                        self.holding.append(_k)
            elif key_type is type(Direction.LEFT):
                if _k in self.holdingDir:
                    return
                for k in self.key_map.keys():
                    if _k == k:
                        self.holdingDir.append(_k)
                        self.inputDir(self.holdingDir)
            elif key_type is type(Hat.TOP):
                # self._logger.debug("Hat pushed")
                if _k in self.holding:
                    return
                for k in self.key_map.keys():
                    if _k == k:
                        self.key.input(self.key_map[_k])
                        self.holding.append(_k)
                        # self._logger.debug(f"stick: {key}")
            # elif key_type is type(Hat.TOP):
            #     self._logger.debug("Hat")
            #     if _k in self.holdingHatDir:
            #         return
            #     for k in self.key_map.keys():
            #         if _k == k:
            #             self.holdingHatDir.append(_k)
            #             self.inputDir(self.holdingHatDir)
            #             # self._logger.debug(f"stick: {key}")
            # self._logger.debug(f"k is {_k}")

        # for special keys
        except AttributeError:
            if key in self.holdingDir:
                return

            for k in self.key_map.keys():
                if key == k:
                    self.holdingDir.append(key)
                    self.inputDir(self.holdingDir)
                    # self._logger.debug(f"stick: {key}")

    def on_release(self, key):
        # self._logger.debug(f"key  is '{key}'")

        if key is None:
            print('unknown key has released')
            self._logger.warning('Unknown key has input')
        try:
            _k = key.char
            key_type = (type(self.key_map[_k]))
        except AttributeError:
            try:
                _k = key
                key_type = (type(self.key_map[_k]))
            except KeyError:
                return
        except Exception as e:
            self._logger.error("Key has not recognized")
            self._logger.error(type(e))
            self._logger.error(e)
            _k = None
            key_type = None

        try:
            if key_type is type(Button.A):
                # self._logger.debug("Button released")
                if _k in self.holding:
                    self.holding.remove(_k)
                    # if not self.holdingDir:
                    #     self.key.inputEnd(self.key_map[_k])
                    self.key.inputEnd(self.key_map[_k])
            elif key_type is type(Direction.LEFT):
                # self._logger.debug("Direction")
                if _k in self.holdingDir:
                    self.holdingDir.remove(_k)
                    if not self.holdingDir:
                        self.key.inputEnd(self.key_map[_k])
                        # self._logger.debug(f"holding {self.holdingDir}")
                    self.inputDir(self.holdingDir)
            elif key_type is type(Hat.TOP):
                # self._logger.debug(f"Hat released, {self.key_map[_k]}")
                if _k in self.holding:
                    self.holding.remove(_k)
                    # self._logger.debug("try")
                    # if not self.holdingDir:
                    #     self.key.inputEnd(self.key_map[_k], unset_hat=True)
                    self.key.inputEnd(self.key_map[_k], unset_hat=True)
            # elif key_type is type(Hat.TOP):
            #     if _k in self.holdingHatDir:
            #         self.holdingHatDir.remove(_k)
            #         if not self.holdingHatDir:
            #             self.key.inputEnd(self.key_map[_k])
            #             # self._logger.debug(f"holding {self.holdingDir}")
            #         self.inputDir(self.holdingHatDir)
            # Todo: Hat のリリース処理追加

            # self._logger.debug("done")
            # self._logger.debug(f"push out {self.key_map[key.char]}")

        except AttributeError as e:
            self._logger.debug(e)
            # if key in self.holdingDir:
            #     self.holdingDir.remove(key)
            #     if self.holdingDir == []:
            #         self.key.inputEnd(self.key_map[key])
            #         # self._logger.debug(f"holding {self.holdingDir}")
            #     self.inputDir(self.holdingDir)

    def inputDir(self, dirs):
        self._logger.debug(dirs)
        if len(dirs) == 0:
            return
        elif len(dirs) == 1:
            self.key.input(self.key_map[dirs[0]])
        elif len(dirs) > 1:
            valid_dirs = dirs[-2:]  # set only last 2 directions
            to_input = []
            if Key.up in valid_dirs:
                if Key.right in valid_dirs:
                    to_input.append(Direction.UP_RIGHT)
                elif Key.left in valid_dirs:
                    to_input.append(Direction.UP_LEFT)
            elif Key.down in valid_dirs:
                if Key.left in valid_dirs:
                    to_input.append(Direction.DOWN_LEFT)
                elif Key.right in valid_dirs:
                    to_input.append(Direction.DOWN_RIGHT)

            # if Key.up in valid_dirs:
            #     if Key.right in valid_dirs:
            #         to_input.append(Direction.UP_RIGHT)
            #     elif Key.left in valid_dirs:
            #         to_input.append(Direction.UP_LEFT)
            # elif Key.down in valid_dirs:
            #     if Key.left in valid_dirs:
            #         to_input.append(Direction.DOWN_LEFT)
            #     elif Key.right in valid_dirs:
            #         to_input.append(Direction.DOWN_RIGHT)
            self.key.input(to_input)
