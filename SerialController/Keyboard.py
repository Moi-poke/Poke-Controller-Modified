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

    def _resolve_key(self, key):
        if key is None:
            return None
        try:
            ch = key.char
        except AttributeError:
            ch = None
        if ch is not None:
            if ch in self.key_map:
                return ch
            if isinstance(ch, str):
                if ch.lower() in self.key_map:
                    return ch.lower()
                if ch.upper() in self.key_map:
                    return ch.upper()
        if key in self.key_map:
            return key
        return None

    def stop(self):
        super().stop()
        if self.key is not None:
            to_release = [
                self.key_map[k]
                for k in (*self.holding, *self.holdingDir, *self.holdingHatDir)
                if k in self.key_map
            ]
            if to_release:
                self.key.inputEnd(to_release, unset_hat=bool(self.holdingHatDir))
        self.holding.clear()
        self.holdingDir.clear()
        self.holdingHatDir.clear()

    def on_press(self, key):
        if self.key is None:
            return
        if key is None:
            print('unknown key has input')
            self._logger.warning('Unknown key has input')
            return

        _k = self._resolve_key(key)
        if _k is None:
            return

        target = self.key_map[_k]
        key_type = type(target)

        if key_type is type(Button.A):
            if _k in self.holding:
                return
            self.key.input(target)
            self.holding.append(_k)
        elif key_type is type(Direction.LEFT):
            if _k in self.holdingDir:
                return
            self.holdingDir.append(_k)
            self.inputDir(self.holdingDir)
        elif key_type is type(Hat.TOP):
            if _k in self.holdingHatDir:
                return
            self.holdingHatDir.append(_k)
            self.inputHat(self.holdingHatDir)

    def on_release(self, key):
        if self.key is None:
            return
        if key is None:
            print('unknown key has released')
            self._logger.warning('Unknown key has input')
            return

        _k = self._resolve_key(key)
        if _k is None:
            return

        target = self.key_map[_k]
        key_type = type(target)

        if key_type is type(Button.A):
            if _k in self.holding:
                self.holding.remove(_k)
                self.key.inputEnd(target, unset_hat=False)
        elif key_type is type(Direction.LEFT):
            if _k in self.holdingDir:
                self.holdingDir.remove(_k)
                if not self.holdingDir:
                    self.key.inputEnd(target, unset_hat=False)
                else:
                    self.inputDir(self.holdingDir)
        elif key_type is type(Hat.TOP):
            if _k in self.holdingHatDir:
                self.holdingHatDir.remove(_k)
                if not self.holdingHatDir:
                    self.key.inputEnd(target, unset_hat=True)
                else:
                    self.inputHat(self.holdingHatDir)

    def inputDir(self, dirs):
        self._logger.debug(dirs)
        if len(dirs) == 0:
            return
        elif len(dirs) == 1:
            self.key.input(self.key_map[dirs[0]])
        else:
            last_two = [self.key_map[k] for k in dirs[-2:]]
            pair_map = {
                (Direction.UP.stick, Direction.UP.x, Direction.UP.y): "UP",
                (Direction.DOWN.stick, Direction.DOWN.x, Direction.DOWN.y): "DOWN",
                (Direction.LEFT.stick, Direction.LEFT.x, Direction.LEFT.y): "LEFT",
                (Direction.RIGHT.stick, Direction.RIGHT.x, Direction.RIGHT.y): "RIGHT",
            }
            names = {pair_map.get((d.stick, d.x, d.y)) for d in last_two}
            if names == {"UP", "RIGHT"}:
                self.key.input([Direction.UP_RIGHT])
            elif names == {"UP", "LEFT"}:
                self.key.input([Direction.UP_LEFT])
            elif names == {"DOWN", "RIGHT"}:
                self.key.input([Direction.DOWN_RIGHT])
            elif names == {"DOWN", "LEFT"}:
                self.key.input([Direction.DOWN_LEFT])
            else:
                self.key.input(last_two[-1])

    def inputHat(self, hats):
        self._logger.debug(hats)
        if len(hats) == 0:
            return
        elif len(hats) == 1:
            self.key.input(self.key_map[hats[0]])
        else:
            last_two = [self.key_map[k] for k in hats[-2:]]
            pair = set(last_two)
            if pair == {Hat.TOP, Hat.RIGHT}:
                self.key.input(Hat.TOP_RIGHT)
            elif pair == {Hat.TOP, Hat.LEFT}:
                self.key.input(Hat.TOP_LEFT)
            elif pair == {Hat.BTM, Hat.RIGHT}:
                self.key.input(Hat.BTM_RIGHT)
            elif pair == {Hat.BTM, Hat.LEFT}:
                self.key.input(Hat.BTM_LEFT)
            else:
                self.key.input(last_two[-1])
