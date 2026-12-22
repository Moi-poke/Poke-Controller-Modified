#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations
from typing import Optional

import configparser
import cv2
import os
import threading
from abc import abstractmethod
from collections import OrderedDict
from time import sleep
import random
import time

# from logging import getLogger, DEBUG, NullHandler
from deprecated import deprecated
from loguru import logger
from os import path
import tkinter as tk
import tkinter.ttk as ttk

import Settings
from LineNotify import Line_Notify
from DiscordNotify import Discord_Notify
from Commands import CommandBase
from .Keys import Button, Direction, KeyPress

import traceback

import numpy as np


# the class For notifying stop signal is sent from Main window
class StopThread(Exception):
    pass


# Python command
class PythonCommand(CommandBase.Command):
    def __init__(self):
        super(PythonCommand, self).__init__()
        self.keys = None
        self.thread = None
        self.alive: bool = True
        self.postProcess = None
        self.message_dialogue = None
        self._stop_event = threading.Event()
        self._pause_lock = threading.Lock()
        self._paused: bool = False
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._wake_event = threading.Event()
        self._line: Optional[Line_Notify] = None
        self._discord: Optional[Discord_Notify] = None

        self.traceback_limit = 5

    def _create_line_notify(self) -> Line_Notify:
        return Line_Notify()

    def _create_discord_notify(self) -> Discord_Notify:
        return Discord_Notify()

    @property
    def Line(self) -> Line_Notify:
        line = getattr(self, "_line", None)
        if line is None:
            line = self._create_line_notify()
            self._line = line
        return line

    @Line.setter
    def Line(self, value: Optional[Line_Notify]) -> None:
        self._line = value

    @property
    def Discord(self) -> Discord_Notify:
        discord = getattr(self, "_discord", None)
        if discord is None:
            discord = self._create_discord_notify()
            self._discord = discord
        return discord

    @Discord.setter
    def Discord(self, value: Optional[Discord_Notify]) -> None:
        self._discord = value

    def __post_init__(self):
        # Line and Discord are initialized lazily on first use.
        pass

    # @abstractclassmethod
    @classmethod
    @abstractmethod
    def do(self):
        pass

    def do_safe(self, ser):
        if self.keys is None:
            self.keys = KeyPress(ser)

        try:
            self.__post_init__()
            if self.alive:
                self.do()
                self.finish()
        except StopThread:
            print("-- finished successfully. --")
            logger.info("Command finished successfully")
        except Exception:
            if self.keys is None:
                self.keys = KeyPress(ser)
            print("例外が発生しました。")
            print("--------------------------------")

            print(traceback.format_exc(limit=self.traceback_limit))
            logger.error(traceback.format_exc(limit=self.traceback_limit))
            print("--------------------------------")
            self.alive = False
            lock = getattr(self, "_pause_lock", None)
            if lock is not None:
                with lock:
                    self._paused = False
            else:
                self._paused = False
            stop_ev = getattr(self, "_stop_event", None)
            if stop_ev is not None:
                stop_ev.set()
            wake_ev = getattr(self, "_wake_event", None)
            if wake_ev is not None:
                wake_ev.set()
            resume_ev = getattr(self, "_resume_event", None)
            if resume_ev is not None:
                resume_ev.set()
            if self.keys is not None:
                self.keys.end()
                self.keys = None
            self.thread = None
            if self.postProcess is not None:
                self.postProcess()
                self.postProcess = None

    @property
    def is_paused(self) -> bool:
        return bool(getattr(self, "_paused", False))

    def pause(self) -> bool:
        lock = getattr(self, "_pause_lock", None)
        if lock is None:
            return False
        with lock:
            if not self.alive or self._paused:
                return False
            self._paused = True
            self._resume_event.clear()
            self._wake_event.set()
        print("-- paused. --")
        logger.info("Command paused")
        return True

    def resume(self) -> bool:
        lock = getattr(self, "_pause_lock", None)
        if lock is None:
            return False
        with lock:
            if not self._paused:
                return False
            self._paused = False
            self._wake_event.clear()
            self._resume_event.set()
        print("-- resumed. --")
        logger.info("Command resumed")
        return True

    def _wait_if_paused(self) -> None:
        if not getattr(self, "_paused", False) or not self.alive:
            return
        stop_ev = getattr(self, "_stop_event", None)
        resume_ev = getattr(self, "_resume_event", None)
        if resume_ev is None:
            return
        saved_holds = None
        if self.keys is not None:
            saved_holds = self.keys.releaseForPause()
        while (
            getattr(self, "_paused", False)
            and self.alive
            and (stop_ev is None or not stop_ev.is_set())
        ):
            resume_ev.wait(0.1)
        if (
            self.alive
            and (stop_ev is None or not stop_ev.is_set())
            and saved_holds
            and self.keys is not None
        ):
            self.keys.restoreAfterPause(saved_holds)

    def start(self, ser, postProcess=None):
        self.alive = True
        lock = getattr(self, "_pause_lock", None)
        if lock is not None:
            with lock:
                self._paused = False
                stop_ev = getattr(self, "_stop_event", None)
                if stop_ev is not None:
                    stop_ev.clear()
                wake_ev = getattr(self, "_wake_event", None)
                if wake_ev is not None:
                    wake_ev.clear()
                resume_ev = getattr(self, "_resume_event", None)
                if resume_ev is not None:
                    resume_ev.set()
        else:
            stop_ev = getattr(self, "_stop_event", None)
            if stop_ev is not None:
                stop_ev.clear()
        self.postProcess = postProcess

        if not self.thread:
            self.thread = threading.Thread(target=self.do_safe, args=(ser,))
            self.thread.start()

    def end(self, ser):
        self.sendStopRequest()

    def sendStopRequest(self):
        if self.alive:
            lock = getattr(self, "_pause_lock", None)
            if lock is not None:
                with lock:
                    self.alive = False
                    self._paused = False
                    stop_ev = getattr(self, "_stop_event", None)
                    if stop_ev is not None:
                        stop_ev.set()
                    wake_ev = getattr(self, "_wake_event", None)
                    if wake_ev is not None:
                        wake_ev.set()
                    resume_ev = getattr(self, "_resume_event", None)
                    if resume_ev is not None:
                        resume_ev.set()
            else:
                self.alive = False
                stop_ev = getattr(self, "_stop_event", None)
                if stop_ev is not None:
                    stop_ev.set()
            print("-- sent a stop request. --")
            logger.info("Sending stop request")

    # NOTE: Use this function if you want to get out from a command loop by yourself
    def finish(self):
        self.alive = False
        lock = getattr(self, "_pause_lock", None)
        if lock is not None:
            with lock:
                self._paused = False
        else:
            self._paused = False
        stop_ev = getattr(self, "_stop_event", None)
        if stop_ev is not None:
            stop_ev.set()
        wake_ev = getattr(self, "_wake_event", None)
        if wake_ev is not None:
            wake_ev.set()
        resume_ev = getattr(self, "_resume_event", None)
        if resume_ev is not None:
            resume_ev.set()
        self.end(self.keys.ser)

    # press button at duration times(s)
    def press(self, buttons, duration=0.1, wait=0.1):
        self.keys.input(buttons)
        self.wait(duration)
        self.keys.inputEnd(buttons)
        self.wait(wait)
        self.checkIfAlive()

    # press button at duration times(s) repeatedly
    def pressRep(self, buttons, repeat, duration=0.1, interval=0.1, wait=0.1):
        for i in range(0, repeat):
            self.press(buttons, duration, 0 if i == repeat - 1 else interval)
        self.wait(wait)

    # add hold buttons
    def hold(self, buttons, wait=0.1):
        self.keys.hold(buttons)
        self.wait(wait)

    # release holding buttons
    def holdEnd(self, buttons):
        self.keys.holdEnd(buttons)
        self.checkIfAlive()

    def _sleep_interruptible(self, wait_time: float) -> None:
        remaining = float(wait_time)
        stop_ev = getattr(self, "_stop_event", None)
        wake_ev = getattr(self, "_wake_event", None)
        if remaining <= 0:
            self._wait_if_paused()
            return
        while (
            remaining > 0
            and self.alive
            and (stop_ev is None or not stop_ev.is_set())
        ):
            if getattr(self, "_paused", False):
                self._wait_if_paused()
                continue
            t0 = time.perf_counter()
            if remaining > 0.002:
                chunk = min(remaining - 0.002, 0.1)
                if wake_ev is not None:
                    wake_ev.wait(chunk)
                elif stop_ev is not None:
                    stop_ev.wait(chunk)
                else:
                    sleep(chunk)
            elif remaining > 0.0005:
                sleep(0.0002)
            else:
                sleep(0.0001)
            remaining -= time.perf_counter() - t0

    # do nothing at wait time(s)
    def short_wait(self, wait):
        self._sleep_interruptible(wait)
        self.checkIfAlive()

    # do nothing at wait time(s)
    def wait(self, wait):
        self._sleep_interruptible(wait)
        self.checkIfAlive()

    def checkIfAlive(self):
        if self.alive and getattr(self, "_paused", False):
            self._wait_if_paused()
        if not self.alive:
            if self.keys is not None:
                self.keys.end()
                self.keys = None
            self.thread = None

            if self.postProcess is not None:
                self.postProcess()
                self.postProcess = None

            # raise exception for exit working thread
            logger.info("Exit from command successfully")
            raise StopThread("exit successfully")
        else:
            return True

    def dialogue(
        self, title: str, message: int | str | list, need: type = list
    ) -> list | dict:
        self.message_dialogue = tk.Toplevel()
        ret = PokeConDialogue(self.message_dialogue, title, message).ret_value(need)
        self.message_dialogue = None
        return ret

    def dialogue6widget(
        self, title: str, dialogue_list: list, need: type = list
    ) -> list | dict:
        self.message_dialogue = tk.Toplevel()
        ret = PokeConDialogue(
            self.message_dialogue, title, dialogue_list, mode=1
        ).ret_value(need)
        self.message_dialogue = None
        return ret

    # Use time glitch

    # Controls the system time and get every-other-day bonus without any punishments
    def timeLeap(self, is_go_back=True):
        self.press(Button.HOME, wait=1)
        self.press(Direction.DOWN)
        self.press(Direction.RIGHT)
        self.press(Direction.RIGHT)
        self.press(Direction.RIGHT)
        self.press(Direction.RIGHT)
        self.press(Direction.RIGHT)
        self.press(Button.A, wait=1.5)  # System Settings
        self.press(Direction.DOWN, duration=2, wait=0.5)

        self.press(Button.A, wait=0.3)  # System Settings > System
        self.press(Direction.DOWN)
        self.press(Direction.DOWN)
        self.press(Direction.DOWN)
        self.press(Direction.DOWN, wait=0.3)
        self.press(Button.A, wait=0.2)  # Date and Time
        self.press(Direction.DOWN, duration=0.7, wait=0.2)

        # increment and decrement
        if is_go_back:
            self.press(Button.A, wait=0.2)
            self.press(Direction.UP, wait=0.2)  # Increment a year
            self.press(Direction.RIGHT, duration=1.5)
            self.press(Button.A, wait=0.5)

            self.press(Button.A, wait=0.2)
            self.press(Direction.LEFT, duration=1.5)
            self.press(Direction.DOWN, wait=0.2)  # Decrement a year
            self.press(Direction.RIGHT, duration=1.5)
            self.press(Button.A, wait=0.5)

        # use only increment
        # for use of faster time leap
        else:
            self.press(Button.A, wait=0.2)
            self.press(Direction.RIGHT)
            self.press(Direction.RIGHT)
            self.press(Direction.UP, wait=0.2)  # increment a day
            self.press(Direction.RIGHT, duration=1)
            self.press(Button.A, wait=0.5)

        self.press(Button.HOME, wait=1)
        self.press(Button.HOME, wait=1)

    @deprecated(reason="Use discord instead")
    def LINE_text(self, txt="", token="token"):
        print("LINE通知は2025/3/31にサービスが終了しました。")
        logger.error("LINE通知は2025/3/31にサービスが終了しました。")
        try:
            self.Line.send_text(txt, token)
        except Exception:
            pass

    def discord_text(
        self, content: str = "", index: int = 0, name: Optional[str] = None
    ) -> bool:
        """
        Discordにテキストメッセージを送信します。

        Args:
            content (str): 送信するテキストメッセージ。デフォルトは空文字列です。
            index (int): メッセージのインデックス番号。デフォルトは0です。
            name Optional(str): 通知先Webhookの名前。indexよりも優先されます。

        Returns:
            bool: 成功時はTrue、失敗時はFalse

        Raises:
            Exception: Discord通知に失敗した場合
        """
        without_image = True
        try:
            if name:
                return self.Discord.send_message(
                    index=index, content=content, name=name, without_image=without_image
                )
            else:
                return self.Discord.send_message(
                    index=index, content=content, without_image=without_image
                )
        except Exception as e:
            logger.error(f"Failed to send Discord text notification: {str(e)}")
            print(traceback.format_exc())
            return False

    # direct serial
    def direct_serial(self, serialcommands: list, waittime: list):
        # 余計なものが付いている可能性があるので確認して削除する
        checkedcommands = []
        for row in serialcommands:
            checkedcommands.append(row.replace("\r", "").replace("\n", ""))
        self.keys.serialcommand_direct_send(checkedcommands, waittime)

    # Reload COM port (temporary function)
    def reload_com_port(self):
        if self.keys.ser.isOpened():
            print("Port is already opened and being closed.")
            self.keys.ser.closeSerial()
            # self.keyPress = None (ここでNoneはNGなはず)
            self.reload_com_port()
        else:
            cfg = configparser.ConfigParser()
            cfg.optionxform = str
            if os.path.isfile(Settings.GuiSettings.SETTING_PATH):
                cfg.read(Settings.GuiSettings.SETTING_PATH, encoding="utf-8")
            com_port = cfg.getint("General Setting", "com_port", fallback=0)
            com_port_name = cfg.get("General Setting", "com_port_name", fallback="")
            baud_rate = cfg.getint("General Setting", "baud_rate", fallback=9600)
            if self.keys.ser.openSerial(com_port, com_port_name, baud_rate):
                print(f"COM Port {com_port} connected successfully")
                logger.debug(f"COM Port {com_port} connected successfully")


class PokeConDialogue(object):
    def __init__(self, parent, title: str, message: int | str | list, mode: int = 0):
        """
        pokecon用ダイアログ生成関数(注意:mode=0と1でmessageの取り扱いが大きく異なる。)
        mode | int: 0のときEntryのみ、1のとき6種類のwidgetに対応
        title | str: タイトル
        message | mode=0の場合 : int/str/list: Entryのラベル、mode=1の場合 : list[widget, widget, ...]: widgetごとの設定をリスト化したもの
        widget | list : widgetごとの設定(ウィジェットの種類によってリストの中身は異なる。以下を参照。)
        checkbox/entryの場合 : [type, subtitle, init] (例) ["check", "Check(例)", True]、["ENTRY", "Entry(例)", "初期値"]
        combobox/radiobutton/spinboxの場合 : [type, subtitle, selectlist, init] (例) ["Combo", "Combo(例)", ["hello", "world"], "hello"]、["RADIO", "Radio(例)", ["dog", "cat"],"dog"]、["Spin", "Spin(例)", list(map(str, range(10))), "3"]
        scaleの場合 : [type, subtitle, min, max, init, digit] (例) ["Scale", "scale(例)", 0, 100, 50.1, 2]
        type | str: widgetの種類(check/combo/entry/radio/spin/scaleのいずれか。大文字小文字は問わない)
        subtitle | str : widgetのタイトル
        init | checkboxの場合bool,scaleの場合int/float,その他str : 初期値
        selectlist | list : 項目のリスト
        min/max | int/float : scaleの最小値と最大値
        digit | int : 有効桁数
        return : なし
        """
        self._ls = None
        self.isOK = None

        self.message_dialogue = parent
        self.message_dialogue.title(title)
        self.message_dialogue.attributes("-topmost", True)
        self.message_dialogue.protocol("WM_DELETE_WINDOW", self.close_window)

        self.main_frame = tk.Frame(self.message_dialogue)
        self.inputs = ttk.Frame(self.main_frame)

        self.title_label = ttk.Label(self.main_frame, text=title, anchor="center")
        self.title_label.grid(
            column=0, columnspan=2, ipadx="10", ipady="10", row=0, sticky="nsew"
        )

        self.dialogue_ls = {}
        x = self.message_dialogue.master.winfo_x()
        w = self.message_dialogue.master.winfo_width()
        y = self.message_dialogue.master.winfo_y()
        h = self.message_dialogue.master.winfo_height()
        w_ = self.message_dialogue.winfo_width()
        h_ = self.message_dialogue.winfo_height()
        self.message_dialogue.geometry(
            f"+{int(x + w / 2 - w_ / 2)}+{int(y + h / 2 - h_ / 2)}"
        )

        if mode == 0:
            self.mode0(message)
        else:
            self.mode1(message)

        self.inputs.grid(
            column=0, columnspan=2, ipadx="10", ipady="10", row=1, sticky="nsew"
        )
        self.inputs.grid_anchor("center")
        self.result = ttk.Frame(self.main_frame)
        self.OK = ttk.Button(self.result, command=self.ok_command)
        self.OK.configure(text="OK")
        self.OK.grid(column=0, row=1)
        self.Cancel = ttk.Button(self.result, command=self.cancel_command)
        self.Cancel.configure(text="Cancel")
        self.Cancel.grid(column=1, row=1, sticky="ew")
        self.result.grid(column=0, columnspan=2, pady=5, row=2, sticky="ew")
        self.result.grid_anchor("center")
        self.main_frame.pack()
        self.message_dialogue.master.wait_window(self.message_dialogue)

    def mode0(self, message: list | str):
        if type(message) is not list:
            message = [message]
        n = len(message)

        for i in range(n):
            self.dialogue_ls[message[i]] = tk.StringVar()
            label = ttk.Label(self.inputs, text=message[i])
            entry = ttk.Entry(self.inputs, textvariable=self.dialogue_ls[message[i]])
            label.grid(column=0, row=i, sticky="nsew", padx=3, pady=3)
            entry.grid(column=1, row=i, sticky="nsew", padx=3, pady=3)

    def mode1(self, dialogue_list: list):
        n = len(dialogue_list)
        frame = []

        scale_label_list = []  # scaleの値を表示するlabelを格納するリスト
        scale_index_list = []  # scaleが何番目のwidgetなのかを格納するリスト
        scale_digit_list = []  # scaleの有効桁数を格納するリスト

        def change_scale_value(
            event=None,
        ):  # scaleのバーを動かしたときにlabelの値を変更するための関数
            for i, (index, fmt) in enumerate(zip(scale_index_list, scale_digit_list)):
                if fmt != 0:
                    val = round(self.dialogue_ls[dialogue_list[index][1]].get(), fmt)
                    scale_label_list[i]["text"] = "%s" % val
                    self.dialogue_ls[dialogue_list[index][1]].set(val)
                else:
                    scale_label_list[i]["text"] = (
                        "%s" % self.dialogue_ls[dialogue_list[index][1]].get()
                    )

        for i in range(n):
            # widgetはすべてframeの中に入れる。scaleの場合、値を示すlabelもフレームの中に入れる。
            frame.append(ttk.LabelFrame(self.inputs, text=dialogue_list[i][1]))

            # Checkbox
            if dialogue_list[i][0].casefold() == "check".casefold():
                self.dialogue_ls[dialogue_list[i][1]] = tk.BooleanVar(
                    value=dialogue_list[i][2]
                )
                widget = ttk.Checkbutton(
                    frame[i], variable=self.dialogue_ls[dialogue_list[i][1]]
                )
                widget.grid(column=0, row=0, sticky="nsew", padx=3, pady=3)
            # Combobox
            elif dialogue_list[i][0].casefold() == "combo".casefold():
                self.dialogue_ls[dialogue_list[i][1]] = tk.StringVar(
                    value=dialogue_list[i][3]
                )
                widget = ttk.Combobox(
                    frame[i],
                    values=dialogue_list[i][2],
                    textvariable=self.dialogue_ls[dialogue_list[i][1]],
                )
                widget.grid(column=0, row=0, sticky="nsew", padx=3, pady=3)
                # widget.current(0)
            # Entry
            elif dialogue_list[i][0].casefold() == "entry".casefold():
                self.dialogue_ls[dialogue_list[i][1]] = tk.StringVar(
                    value=dialogue_list[i][2]
                )
                widget = ttk.Entry(
                    frame[i], textvariable=self.dialogue_ls[dialogue_list[i][1]]
                )
                widget.grid(column=0, row=0, sticky="nsew", padx=3, pady=3)
            # Radiobutton
            elif dialogue_list[i][0].casefold() == "radio".casefold():
                self.dialogue_ls[dialogue_list[i][1]] = tk.StringVar(
                    value=dialogue_list[i][3]
                )
                for j, text0 in enumerate(dialogue_list[i][2]):
                    widget = ttk.Radiobutton(
                        frame[i],
                        text=text0,
                        variable=self.dialogue_ls[dialogue_list[i][1]],
                        value=text0,
                    )
                    widget.grid(column=j, row=0, sticky="nsew", padx=3, pady=3)
            # Scale
            elif dialogue_list[i][0].casefold() == "scale".casefold():
                scale_index_list.append(i)
                scale_digit_list.append(dialogue_list[i][5])
                if dialogue_list[i][5] != 0:  # 浮動小数点数
                    self.dialogue_ls[dialogue_list[i][1]] = tk.DoubleVar(
                        value=dialogue_list[i][4]
                    )
                    scale_label_list.append(
                        tk.Label(
                            frame[i],
                            width=10,
                            text="%s"
                            % round(
                                self.dialogue_ls[dialogue_list[i][1]].get(),
                                dialogue_list[i][5],
                            ),
                        )
                    )
                else:  # 整数
                    self.dialogue_ls[dialogue_list[i][1]] = tk.IntVar(
                        value=dialogue_list[i][4]
                    )
                    scale_label_list.append(
                        tk.Label(
                            frame[i],
                            width=10,
                            text="%s" % self.dialogue_ls[dialogue_list[i][1]].get(),
                        )
                    )
                widget = ttk.Scale(
                    frame[i],
                    from_=dialogue_list[i][2],
                    to=dialogue_list[i][3],
                    variable=self.dialogue_ls[dialogue_list[i][1]],
                    command=change_scale_value,
                )
                scale_label_list[-1].grid(
                    column=0, row=0, sticky="nsew", padx=3, pady=3
                )
                widget.grid(column=1, row=0, sticky="nsew", padx=3, pady=3)
            # Spinbox
            elif dialogue_list[i][0].casefold() == "spin".casefold():
                self.dialogue_ls[dialogue_list[i][1]] = tk.StringVar(
                    value=dialogue_list[i][3]
                )
                widget = ttk.Spinbox(
                    frame[i],
                    values=dialogue_list[i][2],
                    textvariable=self.dialogue_ls[dialogue_list[i][1]],
                )
                widget.grid(column=0, row=0, sticky="nsew", padx=3, pady=3)

            frame[i].grid(column=0, row=i, sticky="nsew", padx=3, pady=3)

        # widgetのサイズをフレームのサイズに合わせる
        for i in range(n):
            if dialogue_list[i][0].casefold() == "scale".casefold():
                frame[i].grid_columnconfigure(0, weight=1)
                frame[i].grid_columnconfigure(1, weight=3)
            else:
                frame[i].grid_columnconfigure(0, weight=1)

    def ret_value(self, need: type) -> list | dict:
        if self.isOK:
            if need == dict:
                return {k: v.get() for k, v in self.dialogue_ls.items()}
            elif need == list:
                return self._ls
            else:
                print(f"Wrong arg. Try Return list.")
                return self._ls
        else:
            return False

    def close_window(self):
        self.message_dialogue.destroy()
        self.isOK = False

    def ok_command(self):
        self._ls = [v.get() for k, v in self.dialogue_ls.items()]
        self.message_dialogue.destroy()
        self.isOK = True

    def cancel_command(self):
        self.message_dialogue.destroy()
        self.isOK = False


TEMPLATE_PATH = "./Template/"
_TEMPLATE_CACHE: OrderedDict[tuple[str, int, int], cv2.Mat] = OrderedDict()
_TEMPLATE_CACHE_LOCK = threading.Lock()
_TEMPLATE_CACHE_MAX = 128


def _get_template_filespec(template_path: str) -> str:
    """
    テンプレート画像ファイルのパスを取得する。
    入力が絶対パスの場合は、`TEMPLATE_PATH`につなげずに返す。
    Args:
        template_path (str): 画像パス
    Returns:
        str: _description_
    """
    if path.isabs(template_path):
        return template_path
    else:
        return path.join(TEMPLATE_PATH, template_path)


def _load_cached_image(filespec: str, flags: int) -> cv2.Mat | None:
    abs_path = path.abspath(filespec)
    try:
        mtime_ns = os.stat(abs_path).st_mtime_ns
    except OSError:
        return cv2.imread(filespec, flags)
    key = (abs_path, flags, mtime_ns)
    with _TEMPLATE_CACHE_LOCK:
        cached = _TEMPLATE_CACHE.get(key)
        if cached is not None:
            _TEMPLATE_CACHE.move_to_end(key)
            return cached
    img = cv2.imread(abs_path, flags)
    if img is not None:
        if isinstance(img, np.ndarray):
            img.flags.writeable = False
        with _TEMPLATE_CACHE_LOCK:
            _TEMPLATE_CACHE[key] = img
            if len(_TEMPLATE_CACHE) > _TEMPLATE_CACHE_MAX:
                _TEMPLATE_CACHE.popitem(last=False)
    return img


class ImageProcPythonCommand(PythonCommand):
    def __init__(self, cam, gui=None):
        super(ImageProcPythonCommand, self).__init__()

        self.camera = cam
        self.gui = gui

        self.gsrc = cv2.cuda_GpuMat()
        self.gtmpl = cv2.cuda_GpuMat()
        self.gresult = cv2.cuda_GpuMat()

    def _create_line_notify(self) -> Line_Notify:
        return Line_Notify(self.camera)

    def _create_discord_notify(self) -> Discord_Notify:
        return Discord_Notify(camera=self.camera)

    def __post_init__(self):
        # Line and Discord are initialized lazily on first use.
        pass

    # Judge if current screenshot contains an image using template matching
    # It's recommended that you use gray_scale option unless the template color wouldn't be cared for performace
    # 現在のスクリーンショットと指定した画像のテンプレートマッチングを行います
    # 色の違いを考慮しないのであればパフォーマンスの点からuse_grayをTrueにしてグレースケール画像を使うことを推奨します
    def isContainTemplate(
        self,
        template_path,
        threshold=0.7,
        use_gray=True,
        show_value=False,
        show_position=True,
        show_only_true_rect=True,
        ms=2000,
        crop=None,
        mask_path=None,
    ):
        if crop is None:
            crop = []
        src = self.camera.readFrame()
        if src is None:
            logger.warning("isContainTemplate: camera.readFrame() returned None")
            return False

        offset_x, offset_y = 0, 0
        if len(crop) == 4:
            offset_x, offset_y = crop[0], crop[1]
            src = src[crop[1] : crop[3], crop[0] : crop[2]]
        if src.size == 0:
            return False

        src = cv2.cvtColor(src, cv2.COLOR_BGR2GRAY) if use_gray else src

        template_spec = _get_template_filespec(template_path)
        template = _load_cached_image(
            template_spec,
            cv2.IMREAD_GRAYSCALE if use_gray else cv2.IMREAD_COLOR,
        )
        if template is None:
            raise FileNotFoundError(f"Template image not found: {template_spec}")

        # mask用画像読み込み
        if mask_path is None:
            mask = None
            method = cv2.TM_CCOEFF_NORMED
        else:
            mask_spec = _get_template_filespec(mask_path)
            mask = _load_cached_image(mask_spec, 0)
            if mask is None:
                raise FileNotFoundError(f"Mask image not found: {mask_spec}")
            method = cv2.TM_CCORR_NORMED

        w, h = template.shape[1], template.shape[0]

        if mask is None:
            res = cv2.matchTemplate(src, template, method)
        else:
            res = cv2.matchTemplate(src, template, method, mask=mask)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)

        if show_value:
            print(template_path + " ZNCC value: " + str(max_val))

        top_left = (max_loc[0] + offset_x, max_loc[1] + offset_y)
        bottom_right = (top_left[0] + w + 1, top_left[1] + h + 1)
        tag = str(time.perf_counter()) + str(random.random())
        if max_val >= threshold:
            if self.gui is not None and show_position:
                # self.gui.delete("ImageRecRect")
                self.gui.ImgRect(
                    *top_left, *bottom_right, outline="blue", tag=tag, ms=ms
                )
            return True
        else:
            if self.gui is not None and show_position and not show_only_true_rect:
                # self.gui.delete("ImageRecRect")
                self.gui.ImgRect(
                    *top_left, *bottom_right, outline="red", tag=tag, ms=ms
                )
            return False

    # 現在のスクリーンショットと指定した複数の画像のテンプレートマッチングを行います
    # 相関値が最も大きい値となった画像のインデックス、各画像のテンプレートマッチングの閾値、閾値判定結果を返します。
    # 色の違いを考慮しないのであればパフォーマンスの点からuse_grayをTrueにしてグレースケール画像を使うことを推奨します
    def isContainTemplate_max(
        self,
        template_path_list,
        threshold=0.7,
        use_gray=True,
        show_value=False,
        show_position=True,
        show_only_true_rect=True,
        ms=2000,
        crop=None,
    ):
        if crop is None:
            crop = []
        src = self.camera.readFrame()
        if src is None:
            logger.warning("isContainTemplate_max: camera.readFrame() returned None")
            return -1, [], []

        offset_x, offset_y = 0, 0
        if len(crop) == 4:
            offset_x, offset_y = crop[0], crop[1]
            src = src[crop[1] : crop[3], crop[0] : crop[2]]
        if src.size == 0:
            return -1, [], []

        src = cv2.cvtColor(src, cv2.COLOR_BGR2GRAY) if use_gray else src

        max_val_list = []
        judge_threshold_list = []
        for template_path in template_path_list:
            template_spec = _get_template_filespec(template_path)
            template = _load_cached_image(
                template_spec,
                cv2.IMREAD_GRAYSCALE if use_gray else cv2.IMREAD_COLOR,
            )
            if template is None:
                raise FileNotFoundError(f"Template image not found: {template_spec}")
            w, h = template.shape[1], template.shape[0]

            method = cv2.TM_CCOEFF_NORMED
            res = cv2.matchTemplate(src, template, method)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)

            if show_value:
                print(template_path + " ZNCC value: " + str(max_val))

            top_left = (max_loc[0] + offset_x, max_loc[1] + offset_y)
            bottom_right = (top_left[0] + w + 1, top_left[1] + h + 1)
            tag = str(time.perf_counter()) + str(random.random())
            max_val_list.append(max_val)
            judge_threshold_list.append(max_val >= threshold)

            if max_val >= threshold:
                if self.gui is not None and show_position:
                    # self.gui.delete("ImageRecRect")
                    self.gui.ImgRect(
                        *top_left, *bottom_right, outline="blue", tag=tag, ms=ms
                    )
            else:
                if self.gui is not None and show_position and not show_only_true_rect:
                    # self.gui.delete("ImageRecRect")
                    self.gui.ImgRect(
                        *top_left, *bottom_right, outline="red", tag=tag, ms=ms
                    )

        return np.argmax(max_val_list), max_val_list, judge_threshold_list

    try:

        def isContainTemplateGPU(
            self,
            template_path,
            threshold=0.7,
            use_gray=True,
            show_value=False,
            not_show_false=True,
        ):
            src = self.camera.readFrame()
            src = cv2.cvtColor(src, cv2.COLOR_BGR2GRAY) if use_gray else src

            self.gsrc.upload(src)

            template = cv2.imread(
                _get_template_filespec(template_path),
                cv2.IMREAD_GRAYSCALE if use_gray else cv2.IMREAD_COLOR,
            )
            self.gtmpl.upload(template)

            method = cv2.TM_CCOEFF_NORMED
            matcher = cv2.cuda.createTemplateMatching(cv2.CV_8UC1, method)
            gresult = matcher.match(self.gsrc, self.gtmpl)
            resultg = gresult.download()
            _, max_val, _, max_loc = cv2.minMaxLoc(resultg)

            if show_value:
                print(template_path + " ZNCC value: " + str(max_val))

            if max_val >= threshold:
                # if use_gray:
                #     src = cv2.cvtColor(src, cv2.COLOR_GRAY2BGR)
                #
                # top_left = max_loc
                # bottom_right = (top_left[0] + w, top_left[1] + h)
                # cv2.rectangle(src, top_left, bottom_right, (255, 0, 255), 2)
                return True
            else:
                return False
    except ModuleNotFoundError:
        pass

    # Get interframe difference binarized image
    # フレーム間差分により2値化された画像を取得
    def getInterframeDiff(self, frame1, frame2, frame3, threshold):
        diff1 = cv2.absdiff(frame1, frame2)
        diff2 = cv2.absdiff(frame2, frame3)

        diff = cv2.bitwise_and(diff1, diff2)

        # binarize
        img_th = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)[1]

        # remove noise
        mask = cv2.medianBlur(img_th, 3)
        return mask

    @deprecated(reason="Use discord instead")
    def LINE_image(self, txt="", token="token"):
        try:
            self.Line.send_text_n_image(txt, token)
        except Exception:
            print("LINE通知は2025/3/31にサービスが終了しました。")
            logger.error("LINE通知は2025/3/31にサービスが終了しました。")

    def discord_image(
        self, content: str = "", index: int = 0, name: Optional[str] = None
    ) -> bool:
        """
        Discordにテキストメッセージを送信します。

        Args:
            content (str): 送信するテキストメッセージ。デフォルトは空文字列です。
            index (int): メッセージのインデックス番号。デフォルトは0です。
            name Optional(str): 通知先Webhookの名前。indexよりも優先されます。

        Returns:
            bool: 成功時はTrue、失敗時はFalse

        Raises:
            Exception: Discord通知に失敗した場合
        """
        try:
            if name:
                return self.Discord.send_message(
                    index=index, content=content, name=name
                )
            else:
                return self.Discord.send_message(index=index, content=content)
        except Exception:
            logger.error("Failed to send Discord image notification.")
            print(traceback.format_exc())
            return False
