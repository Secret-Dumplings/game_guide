#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
现代游戏启动器 - 稳定性修复版
修复了栈缓冲区溢出和崩溃问题
"""

import sys
import os
import json
import subprocess
import webbrowser
import platform
import weakref
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any
from enum import Enum

from PyQt6.QtCore import Qt, QSize, QStandardPaths, QPoint, QSettings, pyqtSignal, QTimer, QUrl
from PyQt6.QtGui import QFont, QAction, QIcon, QPixmap, QColor, QGuiApplication, QDesktopServices
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
                             QLabel, QLineEdit, QMessageBox, QFrame, QDialog,
                             QDialogButtonBox, QFormLayout, QComboBox, QMenu,
                             QFileDialog, QInputDialog, QStyleFactory, QStyle)


# --------------------------------------------------
# 数据层
# --------------------------------------------------
class LaunchType(Enum):
    SHORTCUT = "shortcut"
    STEAM = "steam"
    URL = "url"


@dataclass
class Game:
    name: str
    launch_type: LaunchType
    path: str
    id: str = ""  # 唯一标识符
    category: str = "默认"
    sort_order: int = 0  # 排序顺序

    def __post_init__(self):
        if not self.id:
            self.id = self._generate_id()

    def _generate_id(self) -> str:
        """生成唯一标识符"""
        import hashlib
        import time
        unique_str = f"{self.name}_{self.path}_{time.time()}"
        return hashlib.md5(unique_str.encode()).hexdigest()

    def is_valid(self) -> bool:
        """验证游戏数据是否有效"""
        if not self.name or not self.path:
            return False

        if self.launch_type == LaunchType.STEAM:
            return self._validate_steam_url()
        elif self.launch_type == LaunchType.URL:
            return self.path.startswith(("http://", "https://"))
        else:  # SHORTCUT
            return self._validate_shortcut()

    def _validate_steam_url(self) -> bool:
        """验证Steam URL有效性"""
        if not self.path.startswith("steam://"):
            return False

        # 检查rungameid格式
        if self.path.startswith("steam://rungameid/"):
            try:
                game_id = int(self.path.split("/")[-1])
                return game_id > 0  # 确保game_id > 0
            except ValueError:
                return False

        return True

    def _validate_shortcut(self) -> bool:
        """验证快捷方式有效性"""
        if not os.path.exists(self.path):
            return False

        # Windows平台检查
        if platform.system() == "Windows":
            return self.path.endswith(('.exe', '.lnk', '.url')) or os.path.isfile(self.path)

        # macOS平台检查
        elif platform.system() == "Darwin":
            return self.path.endswith('.app') or os.path.isfile(self.path) or os.path.isdir(self.path)

        # Linux平台检查
        else:
            # 检查是否为可执行文件或.desktop文件
            if os.path.isfile(self.path):
                # 检查可执行权限或.desktop文件
                if os.access(self.path, os.X_OK) or self.path.endswith('.desktop'):
                    # 对于.desktop文件，检查Exec行是否存在
                    if self.path.endswith('.desktop'):
                        try:
                            with open(self.path, 'r', encoding='utf-8') as f:
                                content = f.read()
                                return 'Exec=' in content
                        except:
                            return False
                    return True
            return False

        return True


class GameModel:
    """负责游戏数据的持久化与查重"""

    def __init__(self):
        config_dir = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppConfigLocation))
        config_dir.mkdir(parents=True, exist_ok=True)
        self.db_file = config_dir / "games.json"
        self.games: List[Game] = []
        self.categories: List[str] = ["默认"]
        self.load()

    def load(self):
        """从JSON文件加载游戏数据"""
        if self.db_file.exists():
            try:
                with open(self.db_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                    # 检查数据格式是否正确
                    if not isinstance(data, dict) or "games" not in data:
                        print("游戏库文件格式错误，将使用空数据")
                        self.games = []
                        self.categories = ["默认"]
                        return

                    # 加载游戏
                    self.games = []
                    for g in data.get("games", []):
                        try:
                            # 将字符串转换为LaunchType枚举
                            launch_type_str = g.get("launch_type", "shortcut")
                            launch_type = LaunchType(launch_type_str)

                            game = Game(
                                name=g.get("name", ""),
                                launch_type=launch_type,
                                path=g.get("path", ""),
                                id=g.get("id", ""),
                                category=g.get("category", "默认"),
                                sort_order=g.get("sort_order", 0)
                            )
                            self.games.append(game)
                        except Exception as e:
                            print(f"加载游戏时出错: {e}")
                            continue

                    # 加载分类
                    self.categories = data.get("categories", ["默认"])

            except json.JSONDecodeError:
                print("游戏库文件格式错误，将使用空数据")
                self.games = []
                self.categories = ["默认"]
            except Exception as e:
                print(f"加载游戏库失败: {e}")
                self.games = []
                self.categories = ["默认"]

    def save(self):
        """保存游戏数据到JSON文件"""
        try:
            # 将LaunchType枚举转换为字符串
            games_data = []
            for game in self.games:
                game_dict = {
                    "name": game.name,
                    "launch_type": game.launch_type.value,  # 使用枚举值而不是枚举对象
                    "path": game.path,
                    "id": game.id,
                    "category": game.category,
                    "sort_order": game.sort_order
                }
                games_data.append(game_dict)

            data = {
                "games": games_data,
                "categories": self.categories
            }

            with open(self.db_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"保存游戏库失败: {e}")

    def add(self, game: Game) -> bool:
        """添加游戏，返回是否成功"""
        # 检查重复（名称和路径都相同）
        if any(g.name == game.name and g.path == game.path for g in self.games):
            return False

        # 检查有效性
        if not game.is_valid():
            return False

        # 检查名称长度
        if len(game.name) > 100:
            game.name = game.name[:100] + "..."

        self.games.append(game)
        self.save()
        return True

    def remove(self, game: Game):
        """移除游戏"""
        self.games = [g for g in self.games if g.id != game.id]
        self.save()

    def update(self, game: Game) -> bool:
        """更新游戏信息，检查唯一性"""
        # 检查是否有其他游戏具有相同的名称和路径
        for g in self.games:
            if g.id != game.id and g.name == game.name and g.path == game.path:
                return False  # 存在冲突

        for i, g in enumerate(self.games):
            if g.id == game.id:
                # 检查名称长度
                if len(game.name) > 100:
                    game.name = game.name[:100] + "..."

                self.games[i] = game
                self.save()
                return True
        return False

    def get_games_by_category(self, category: str) -> List[Game]:
        """按分类获取游戏"""
        return [g for g in self.games if g.category == category]

    def add_category(self, category: str):
        """添加分类"""
        if category and category not in self.categories:
            self.categories.append(category)
            self.save()

    def remove_category(self, category: str):
        """移除分类，确保不越界"""
        if category in self.categories and category != "默认":
            # 将该分类的游戏移到默认分类
            for game in self.games:
                if game.category == category:
                    game.category = "默认"

            self.categories.remove(category)
            self.save()


# --------------------------------------------------
# 启动器服务
# --------------------------------------------------
class LaunchService:
    @staticmethod
    def run(game: Game, parent=None) -> bool:
        """启动游戏，返回是否成功"""
        if not game.is_valid():
            QMessageBox.warning(parent, "警告", "路径或 URL 无效！")
            return False

        try:
            if game.launch_type == LaunchType.STEAM:
                LaunchService._open_steam(game.path, parent)
            elif game.launch_type == LaunchType.URL:
                LaunchService._open_url(game.path, parent)
            else:  # SHORTCUT
                LaunchService._open_shortcut(game.path, parent)
            return True
        except Exception as e:
            QMessageBox.critical(parent, "错误", f"启动失败：{e}")
            return False

    @staticmethod
    def _open_steam(url: str, parent=None):
        """打开Steam URL"""
        try:
            webbrowser.open(url)
        except webbrowser.Error as e:
            QMessageBox.critical(parent, "错误", f"无法打开Steam链接: {e}")

    @staticmethod
    def _open_url(url: str, parent=None):
        """打开普通URL"""
        try:
            webbrowser.open(url)
        except webbrowser.Error as e:
            QMessageBox.critical(parent, "错误", f"无法打开URL: {e}")

    @staticmethod
    def _open_shortcut(path: str, parent=None):
        """跨平台打开快捷方式/可执行文件"""
        try:
            system = platform.system()

            if system == "Windows":
                # Windows平台
                if path.endswith('.lnk'):
                    try:
                        import winshell
                        shortcut = winshell.shortcut(path)
                        os.startfile(shortcut.path)
                    except ImportError:
                        # 回退到直接启动
                        os.startfile(path)
                    except Exception:
                        # 如果winshell解析失败，也回退到直接启动
                        os.startfile(path)
                else:
                    os.startfile(path)

            elif system == "Darwin":
                # macOS平台
                if path.endswith('.app') or '.app/' in path:
                    # 如果路径包含.app/Contents，向上截取到.app目录
                    if '.app/Contents' in path:
                        app_path = path.split('.app/Contents')[0] + '.app'
                        if os.path.exists(app_path):
                            path = app_path
                    # 使用open -n允许启动多个实例
                    subprocess.Popen(["open", "-n", path])
                else:
                    subprocess.Popen(["open", path])

            else:
                # Linux平台
                if path.endswith('.desktop'):
                    # 检查可执行权限
                    if not os.access(path, os.X_OK):
                        QMessageBox.warning(parent, "提示", "请先给 .desktop 文件添加执行权限")
                        return

                    # 检查Exec行是否存在
                    try:
                        with open(path, 'r', encoding='utf-8') as f:
                            content = f.read()
                            if 'Exec=' not in content:
                                QMessageBox.warning(parent, "错误", ".desktop文件缺少Exec行")
                                return
                    except:
                        QMessageBox.warning(parent, "错误", "无法读取.desktop文件")
                        return

                # 尝试使用xdg-open
                try:
                    subprocess.Popen(["xdg-open", path])
                except FileNotFoundError:
                    # 回退到QDesktopServices
                    try:
                        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                    except Exception as e:
                        QMessageBox.critical(parent, "错误", f"无法启动程序: {e}")

        except Exception as e:
            raise Exception(f"无法打开文件: {e}")

    @staticmethod
    def open_containing_folder(path: str, parent=None):
        """打开文件所在目录"""
        try:
            folder = os.path.dirname(path) if os.path.isfile(path) else path
            system = platform.system()

            if system == "Windows":
                os.startfile(folder)
            elif system == "Darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])

        except Exception as e:
            QMessageBox.critical(parent, "错误", f"无法打开目录: {e}")


# --------------------------------------------------
# 添加/编辑游戏对话框（带校验）
# --------------------------------------------------
class GameDialog(QDialog):
    def __init__(self, parent=None, game: Optional[Game] = None, categories: List[str] = None):
        super().__init__(parent)
        self.game = game
        self.categories = categories or ["默认"]
        self.setWindowTitle("编辑游戏" if game else "添加新游戏")
        self.setMinimumSize(450, 350)  # 使用最小大小而不是固定大小

        # 名称输入
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("例如：Cyberpunk 2077")
        self.name_input.textChanged.connect(self._validate)

        if game:
            self.name_input.setText(game.name)

        # 类型选择
        self.type_combo = QComboBox()
        self.type_combo.addItems(["快捷方式", "Steam", "URL"])
        self.type_combo.currentIndexChanged.connect(self._update_path_placeholder)
        self.type_combo.currentIndexChanged.connect(self._validate)

        if game:
            index = {"shortcut": 0, "steam": 1, "url": 2}[game.launch_type.value]
            self.type_combo.setCurrentIndex(index)

        # 路径输入
        self.path_input = QLineEdit()
        self.path_input.textChanged.connect(self._validate)

        if game:
            self.path_input.setText(game.path)

        # 浏览按钮
        self.browse_btn = QPushButton("浏览...")
        self.browse_btn.clicked.connect(self._browse_file)

        self._update_path_placeholder()

        # 分类选择
        self.category_combo = QComboBox()
        self.category_combo.addItems(self.categories)

        if game:
            index = self.category_combo.findText(game.category)
            if index >= 0:
                self.category_combo.setCurrentIndex(index)

        # 按钮组
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                        QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setEnabled(bool(game))  # 编辑模式下默认启用

        # 表单布局
        form = QFormLayout()
        form.addRow("游戏名称:", self.name_input)
        form.addRow("启动类型:", self.type_combo)

        path_layout = QHBoxLayout()
        path_layout.addWidget(self.path_input)
        path_layout.addWidget(self.browse_btn)
        form.addRow("路径/URL:", path_layout)

        form.addRow("分类:", self.category_combo)

        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.buttons)

        if not game:
            self._validate()  # 添加模式下初始验证

    def _update_path_placeholder(self):
        """根据选择的类型更新路径输入框的提示文本"""
        type_index = self.type_combo.currentIndex()
        if type_index == 0:  # 快捷方式
            self.path_input.setPlaceholderText("选择可执行文件或快捷方式")
            self.browse_btn.setVisible(True)
        elif type_index == 1:  # Steam
            self.path_input.setPlaceholderText("例如: steam://rungameid/220")
            self.browse_btn.setVisible(False)
        else:  # URL
            self.path_input.setPlaceholderText("例如: https://store.steampowered.com/app/220")
            self.browse_btn.setVisible(False)

    def _browse_file(self):
        """浏览文件对话框"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择游戏可执行文件或快捷方式",
            "", "所有文件 (*);;可执行文件 (*.exe);;快捷方式 (*.lnk *.desktop);;应用程序 (*.app)"
        )

        if file_path:
            self.path_input.setText(file_path)

            # 自动提取文件名作为游戏名称
            if not self.name_input.text():
                name = os.path.splitext(os.path.basename(file_path))[0]
                self.name_input.setText(name)

    def _validate(self):
        """验证输入有效性"""
        name_ok = bool(self.name_input.text().strip())
        path_ok = bool(self.path_input.text().strip())
        self.ok_button.setEnabled(name_ok and path_ok)

    def get_game(self) -> Game:
        """获取游戏数据"""
        launch_type_map = {
            0: LaunchType.SHORTCUT,
            1: LaunchType.STEAM,
            2: LaunchType.URL
        }

        return Game(
            name=self.name_input.text().strip(),
            launch_type=launch_type_map[self.type_combo.currentIndex()],
            path=self.path_input.text().strip(),
            category=self.category_combo.currentText()
        )


# --------------------------------------------------
# 单行自定义控件
# --------------------------------------------------
class GameItemWidget(QWidget):
    # 自定义信号
    requestEdit = pyqtSignal(object)  # 发射Game对象
    requestDelete = pyqtSignal(object)
    requestOpenFolder = pyqtSignal(object)
    requestCopyPath = pyqtSignal(object)
    launchRequested = pyqtSignal(object)  # 新增：发射Game对象

    def __init__(self, game: Game, parent=None):
        super().__init__(parent)
        self.game = game
        self._game_ref = weakref.ref(game)  # 使用弱引用避免循环引用

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 5, 10, 5)

        # 游戏图标
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(32, 32)
        self.icon_label.setStyleSheet("background-color: #3a3a50; border-radius: 4px;")
        self._load_icon()
        lay.addWidget(self.icon_label)

        # 游戏信息区域
        info = QWidget()
        info_lay = QVBoxLayout(info)
        info_lay.setContentsMargins(5, 0, 0, 0)

        self.name_label = QLabel(game.name)
        self.name_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.name_label.setWordWrap(True)

        type_text = {
            LaunchType.SHORTCUT: "快捷方式",
            LaunchType.STEAM: "Steam",
            LaunchType.URL: "网页"
        }.get(game.launch_type, "未知")

        self.type_label = QLabel(f"类型: {type_text} | 分类: {game.category}")
        self.type_label.setStyleSheet("font-size: 12px; color: #888;")

        info_lay.addWidget(self.name_label)
        info_lay.addWidget(self.type_label)
        lay.addWidget(info, 1)

        # 启动按钮
        self.launch_btn = QPushButton("启动")
        self.launch_btn.setFixedSize(80, 30)
        self.launch_btn.clicked.connect(self._launch)
        lay.addWidget(self.launch_btn)

        self.setStyleSheet("""
            GameItemWidget{background-color:#2d2d3e;border-radius:5px;margin:2px;}
            GameItemWidget:hover{background-color:#38384a;}
            QPushButton{background-color:#6c5ce7;color:white;border:none;border-radius:5px;font-weight:bold;}
            QPushButton:hover{background-color:#5d4ac4;}
            QPushButton:pressed{background-color:#4a3aa3;}
        """)

        # 设置右键菜单策略
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def _load_icon(self):
        """加载游戏图标"""
        try:
            # 尝试加载默认图标
            default_icon = QIcon.fromTheme("applications-games")
            if default_icon.isNull():
                # 使用内置图标
                default_icon = QIcon(":games.png")

            pixmap = default_icon.pixmap(32, 32)
            if pixmap.isNull():
                # 创建纯色图标作为占位符
                pixmap = QPixmap(32, 32)
                pixmap.fill(QColor('#6c5ce7'))

            self.icon_label.setPixmap(pixmap)
        except Exception:
            # 创建纯色图标作为占位符
            pixmap = QPixmap(32, 32)
            pixmap.fill(QColor('#6c5ce7'))
            self.icon_label.setPixmap(pixmap)

    def _launch(self):
        """启动游戏"""
        game = self._game_ref()
        if game:
            self.launchRequested.emit(game)

    def _show_context_menu(self, pos: QPoint):
        """显示右键菜单"""
        menu = QMenu(self)

        # 启动操作
        launch_action = QAction("启动", self)
        launch_action.triggered.connect(self._launch)
        menu.addAction(launch_action)

        menu.addSeparator()

        game = self._game_ref()
        if not game:
            return

        # 编辑操作
        edit_action = QAction("编辑", self)
        edit_action.triggered.connect(lambda: self.requestEdit.emit(game))
        menu.addAction(edit_action)

        # 打开所在目录
        if game.launch_type == LaunchType.SHORTCUT:
            open_folder_action = QAction("打开所在目录", self)
            open_folder_action.triggered.connect(lambda: self.requestOpenFolder.emit(game))
            menu.addAction(open_folder_action)

        # 复制路径
        copy_path_action = QAction("复制路径", self)
        copy_path_action.triggered.connect(lambda: self.requestCopyPath.emit(game))
        menu.addAction(copy_path_action)

        menu.addSeparator()

        # 删除操作
        delete_action = QAction("删除", self)
        delete_action.triggered.connect(lambda: self.requestDelete.emit(game))
        menu.addAction(delete_action)

        menu.exec(self.mapToGlobal(pos))

    def mouseDoubleClickEvent(self, event):
        """双击事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._launch()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


# --------------------------------------------------
# 游戏列表控件
# --------------------------------------------------
class GameListWidget(QListWidget):
    # 自定义信号
    itemLaunched = pyqtSignal(object)  # 发射Game对象

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlternatingRowColors(True)
        self.setSpacing(2)
        self.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.model().rowsMoved.connect(self._on_rows_moved)

    def _on_rows_moved(self, parent, start, end, destination, row):
        """处理拖拽排序"""
        # 使用单次定时器异步处理，避免拖拽事件阻塞
        QTimer.singleShot(0, self._update_sort_orders)

    def _update_sort_orders(self):
        """更新排序顺序，只有真正改变时才保存"""
        changed = False
        for i in range(self.count()):
            item = self.item(i)
            widget = self.itemWidget(item)
            if widget and hasattr(widget, 'game'):
                game = widget.game
                if game.sort_order != i:
                    game.sort_order = i
                    changed = True

        if changed:
            # 通知父窗口更新模型
            self.parent().gamesReordered.emit()


# --------------------------------------------------
# 主窗口
# --------------------------------------------------
class ModernGameLauncher(QMainWindow):
    # 自定义信号
    gamesReordered = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("现代游戏启动器")
        self.resize(900, 700)

        # 应用设置
        self.settings = QSettings("GameLauncher", "ModernGameLauncher")

        # 数据模型
        self.model = GameModel()

        # 剪切板对象
        self.clipboard = QGuiApplication.clipboard()

        # UI初始化
        self.init_ui()

        # 加载窗口状态
        self._load_window_state()

        # 连接信号
        self.gamesReordered.connect(self._on_games_reordered)

        # 初始加载
        self.reload_list()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(15, 15, 15, 15)
        main_lay.setSpacing(10)

        # 标题和搜索栏
        title_bar = QWidget()
        title_lay = QHBoxLayout(title_bar)
        title_lay.setContentsMargins(0, 0, 0, 0)

        title = QLabel("游戏启动器")
        title_font = QFont()
        title_font.setPointSize(20)
        title_font.setBold(True)
        title.setFont(title_font)
        title_lay.addWidget(title)

        title_lay.addStretch()

        # 搜索框
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索游戏...")
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.search_input.setFixedWidth(200)
        title_lay.addWidget(self.search_input)

        main_lay.addWidget(title_bar)

        # 分类筛选
        category_bar = QWidget()
        category_lay = QHBoxLayout(category_bar)
        category_lay.setContentsMargins(0, 0, 0, 0)

        category_label = QLabel("分类:")
        category_lay.addWidget(category_label)

        self.category_combo = QComboBox()
        self.category_combo.addItems(self.model.categories)
        self.category_combo.currentTextChanged.connect(self._on_category_changed)
        category_lay.addWidget(self.category_combo)

        category_lay.addStretch()

        # 添加分类按钮
        self.add_category_btn = QPushButton("添加分类")
        self.add_category_btn.clicked.connect(self._add_category)
        category_lay.addWidget(self.add_category_btn)

        # 管理分类按钮
        self.manage_categories_btn = QPushButton("管理分类")
        self.manage_categories_btn.clicked.connect(self._manage_categories)
        category_lay.addWidget(self.manage_categories_btn)

        main_lay.addWidget(category_bar)

        # 游戏列表
        self.games_list = GameListWidget()
        self.games_list.itemLaunched.connect(self._launch_game)
        main_lay.addWidget(self.games_list, 1)

        # 底部按钮栏
        button_bar = QWidget()
        button_lay = QHBoxLayout(button_bar)
        button_lay.setContentsMargins(0, 0, 0, 0)

        # 添加游戏按钮
        self.add_btn = QPushButton("添加游戏")
        self.add_btn.clicked.connect(self._show_add_dialog)
        button_lay.addWidget(self.add_btn)

        # 导入Steam游戏按钮
        self.import_steam_btn = QPushButton("导入Steam游戏")
        self.import_steam_btn.clicked.connect(self._import_steam_games)
        button_lay.addWidget(self.import_steam_btn)

        button_lay.addStretch()

        # 主题切换按钮
        self.theme_btn = QPushButton("切换主题")
        self.theme_btn.clicked.connect(self._toggle_theme)
        button_lay.addWidget(self.theme_btn)

        main_lay.addWidget(button_bar)

        # 应用样式
        self._apply_theme()

    def _apply_theme(self):
        """应用当前主题"""
        theme = self.settings.value("theme", "dark")

        if theme == "dark":
            self.setStyleSheet("""
                QMainWindow{background-color:#1e1e2e;color:#cdd6f4;}
                QListWidget{background-color:#2d2d3e;border:none;border-radius:5px;outline:0;}
                QListWidget::item:selected{background-color:#6c5ce7;border-radius:5px;}
                QPushButton{background-color:#6c5ce7;color:white;border:none;padding:8px 16px;border-radius:5px;font-weight:bold;}
                QPushButton:hover{background-color:#5d4ac4;}
                QPushButton:pressed{background-color:#4a3aa3;}
                QLineEdit{background-color:#2d2d3e;border:1px solid #45455a;border-radius:5px;padding:8px;color:#cdd6f4;selection-background-color:#6c5ce7;}
                QLineEdit:focus{border:1px solid #6c5ce7;}
                QLabel{color:#cdd6f4;}
                QComboBox{background-color:#2d2d3e;border:1px solid #45455a;border-radius:5px;padding:5px;color:#cdd6f4;}
                QComboBox:focus{border:1px solid #6c5ce7;}
                QComboBox QAbstractItemView{background-color:#2d2d3e;color:#cdd6f4;selection-background-color:#6c5ce7;}
            """)
        else:
            # 浅色主题
            self.setStyleSheet("""
                QMainWindow{background-color:#f5f5f5;color:#333333;}
                QListWidget{background-color:#ffffff;border:1px solid #cccccc;border-radius:5px;outline:0;}
                QListWidget::item:selected{background-color:#6c5ce7;border-radius:5px;color:white;}
                QPushButton{background-color:#6c5ce7;color:white;border:none;padding:8px 16px;border-radius:5px;font-weight:bold;}
                QPushButton:hover{background-color:#5d4ac4;}
                QPushButton:pressed{background-color:#4a3aa3;}
                QLineEdit{background-color:#ffffff;border:1px solid #cccccc;border-radius:5px;padding:8px;color:#333333;selection-background-color:#6c5ce7;}
                QLineEdit:focus{border:1px solid #6c5ce7;}
                QLabel{color:#333333;}
                QComboBox{background-color:#ffffff;border:1px solid #cccccc;border-radius:5px;padding:5px;color:#333333;}
                QComboBox:focus{border:1px solid #6c5ce7;}
                QComboBox QAbstractItemView{background-color:#ffffff;color:#333333;selection-background-color:#6c5ce7;}
            """)

        # 更新按钮文本
        self.theme_btn.setText("切换到浅色主题" if theme == "dark" else "切换到深色主题")

    def _toggle_theme(self):
        """切换主题"""
        current_theme = self.settings.value("theme", "dark")
        new_theme = "light" if current_theme == "dark" else "dark"
        self.settings.setValue("theme", new_theme)
        self._apply_theme()

    def _load_window_state(self):
        """加载窗口状态"""
        # 恢复窗口大小和位置
        if self.settings.value("window_geometry"):
            self.restoreGeometry(self.settings.value("window_geometry"))

            # 检查窗口是否在屏幕内
            if not self._is_window_on_screen():
                self.center_window()

        # 恢复当前分类
        current_category = self.settings.value("current_category", "默认")
        index = self.category_combo.findText(current_category)
        if index >= 0:
            self.category_combo.setCurrentIndex(index)

    def _is_window_on_screen(self):
        """检查窗口是否在屏幕内"""
        screen_geometry = QGuiApplication.primaryScreen().availableGeometry()
        window_geometry = self.frameGeometry()
        return screen_geometry.intersects(window_geometry)

    def center_window(self):
        """将窗口居中显示"""
        screen_geometry = QGuiApplication.primaryScreen().availableGeometry()
        x = (screen_geometry.width() - self.width()) /  2
        y = (screen_geometry.height() - self.height()) /  2
        self.move(int(x), int(y))

    def closeEvent(self, event):
        """保存窗口状态"""
        self.settings.setValue("window_geometry", self.saveGeometry())
        self.settings.setValue("current_category", self.category_combo.currentText())
        super().closeEvent(event)

    def reload_list(self):
        """重新加载游戏列表"""
        # 保存当前滚动位置和选中项
        scroll_pos = self.games_list.verticalScrollBar().value()
        current_row = self.games_list.currentRow()

        # 先断开所有信号并移除widget
        for i in range(self.games_list.count()):
            item = self.games_list.item(i)
            widget = self.games_list.itemWidget(item)
            if widget:
                try:
                    # 断开所有信号
                    widget.requestEdit.disconnect()
                    widget.requestDelete.disconnect()
                    widget.requestOpenFolder.disconnect()
                    widget.requestCopyPath.disconnect()
                    widget.launchRequested.disconnect()
                except:
                    pass
                # 移除widget
                self.games_list.setItemWidget(item, None)
            # 清除引用
            item.setData(Qt.ItemDataRole.UserRole, None)

        self.games_list.clear()

        # 获取当前分类
        category = self.category_combo.currentText()
        games = self.model.get_games_by_category(category)

        # 应用搜索过滤
        search_text = self.search_input.text().lower()
        if search_text:
            games = [g for g in games if search_text in g.name.lower()]

        # 按排序顺序排序
        games.sort(key=lambda x: x.sort_order)

        for game in games:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 60))
            widget = GameItemWidget(game)

            # 连接信号
            widget.requestEdit.connect(self._edit_game)
            widget.requestDelete.connect(self._delete_game)
            widget.requestOpenFolder.connect(self._open_game_folder)
            widget.requestCopyPath.connect(self._copy_game_path)
            widget.launchRequested.connect(self._launch_game)

            # 保持对widget的引用，避免内存泄漏
            item.setData(Qt.ItemDataRole.UserRole, widget)
            self.games_list.addItem(item)
            self.games_list.setItemWidget(item, widget)

        # 恢复滚动位置和选中项
        self.games_list.verticalScrollBar().setValue(scroll_pos)
        if 0 <= current_row < self.games_list.count():
            self.games_list.setCurrentRow(current_row)

    def _on_search_text_changed(self, text):
        """搜索文本变化处理"""
        self.reload_list()

    def _on_category_changed(self, category):
        """分类变化处理"""
        self.reload_list()

    def _on_games_reordered(self):
        """游戏重新排序处理"""
        # 使用单次定时器异步保存
        QTimer.singleShot(0, self._save_sort_orders)

    def _save_sort_orders(self):
        """保存排序顺序"""
        for i in range(self.games_list.count()):
            item = self.games_list.item(i)
            widget = self.games_list.itemWidget(item)
            if widget and hasattr(widget, 'game'):
                self.model.update(widget.game)

    def _show_add_dialog(self):
        """显示添加游戏对话框"""
        try:
            dlg = GameDialog(self, categories=self.model.categories)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                game = dlg.get_game()
                if self.model.add(game):
                    self.reload_list()
                    QMessageBox.information(self, "成功", "游戏添加成功")
                else:
                    QMessageBox.warning(self, "警告", "添加失败：游戏已存在或路径无效")
        except Exception as e:
            print(f"添加游戏对话框错误: {e}")
            QMessageBox.critical(self, "错误", f"添加游戏时发生错误: {e}")

    def _edit_game(self, game):
        """编辑游戏"""
        try:
            dlg = GameDialog(self, game=game, categories=self.model.categories)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                new_game = dlg.get_game()
                new_game.id = game.id  # 保持ID不变
                if self.model.update(new_game):
                    self.reload_list()
                    QMessageBox.information(self, "成功", "游戏信息已更新")
                else:
                    QMessageBox.warning(self, "警告", "更新失败：存在同名同路径的游戏")
        except Exception as e:
            print(f"编辑游戏错误: {e}")
            QMessageBox.critical(self, "错误", f"编辑游戏时发生错误: {e}")

    def _delete_game(self, game):
        """删除游戏"""
        # 检查游戏是否仍然存在
        if not any(g.id == game.id for g in self.model.games):
            return

        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除游戏 '{game.name}' 吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            self.model.remove(game)
            self.reload_list()

    def _launch_game(self, game):
        """启动游戏"""
        LaunchService.run(game, self)

    def _open_game_folder(self, game):
        """打开游戏所在目录"""
        if game.launch_type == LaunchType.SHORTCUT:
            LaunchService.open_containing_folder(game.path, self)
        else:
            QMessageBox.information(self, "提示", "此游戏类型不支持打开所在目录")

    def _copy_game_path(self, game):
        """复制游戏路径到剪贴板"""
        self.clipboard.setText(game.path)
        QMessageBox.information(self, "成功", "路径已复制到剪贴板")

    def _add_category(self):
        """添加新分类"""
        name, ok = QInputDialog.getText(self, "添加分类", "请输入分类名称:")
        if ok and name:
            if name in self.model.categories:
                QMessageBox.warning(self, "警告", "分类已存在")
            else:
                self.model.add_category(name)
                self.category_combo.addItem(name)
                self.category_combo.setCurrentText(name)

    def _manage_categories(self):
        """管理分类"""
        # 获取当前选中的分类
        current_category = self.category_combo.currentText()

        # 显示分类管理对话框
        action, ok = QInputDialog.getItem(
            self, "管理分类", "选择要删除的分类:",
            self.model.categories, 0, False
        )

        if ok and action:
            if action == "默认":
                QMessageBox.warning(self, "警告", "不能删除默认分类")
            else:
                reply = QMessageBox.question(
                    self, "确认删除",
                    f"确定要删除分类 '{action}' 吗？该分类下的游戏将移动到默认分类。",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )

                if reply == QMessageBox.StandardButton.Yes:
                    self.model.remove_category(action)

                    # 更新分类下拉框
                    self.category_combo.clear()
                    self.category_combo.addItems(self.model.categories)

                    # 确保不越界
                    if current_category == action:
                        self.category_combo.setCurrentText("默认")
                    elif current_category in self.model.categories:
                        self.category_combo.setCurrentText(current_category)
                    else:
                        self.category_combo.setCurrentText("默认")

                    self.reload_list()

    def _import_steam_games(self):
        """导入Steam游戏"""
        # 尝试从Steam安装目录获取游戏列表
        steam_path = self._find_steam_path()
        if not steam_path:
            QMessageBox.warning(self, "错误", "未找到Steam安装路径")
            return

        # 这里可以添加从Steam获取已安装游戏列表的逻辑
        QMessageBox.information(self, "导入Steam游戏", "Steam游戏导入功能将在未来版本中提供")

    def _find_steam_path(self):
        """查找Steam安装路径"""
        system = platform.system()

        if system == "Windows":
            # 检查常见安装路径
            possible_paths = [
                os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Steam"),
                os.path.join(os.environ.get("ProgramFiles", ""), "Steam"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Steam")
            ]

            for path in possible_paths:
                if os.path.exists(path):
                    return path

        elif system == "Darwin":
            # macOS
            path = os.path.expanduser("~/Library/Application Support/Steam")
            if os.path.exists(path):
                return path

        else:
            # Linux
            path = os.path.expanduser("~/.steam/steam")
            if os.path.exists(path):
                return path

        return None


# --------------------------------------------------
# 入口
# --------------------------------------------------
if __name__ == "__main__":
    # 设置高DPI缩放
    if hasattr(Qt, 'AA_EnableHighDpiScaling'):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, 'AA_UseHighDpiPixmaps'):
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("GameLauncher")
    app.setApplicationVersion("1.0.0")

    # 设置应用程序样式
    app.setStyle(QStyleFactory.create("Fusion"))


    # 异常处理
    def excepthook(exctype, value, traceback):
        print(f"未捕获的异常: {exctype.__name__}: {value}")
        sys.__excepthook__(exctype, value, traceback)


    sys.excepthook = excepthook

    try:
        w = ModernGameLauncher()
        w.show()
        sys.exit(app.exec())
    except Exception as e:
        print(f"应用程序启动错误: {e}")
        QMessageBox.critical(None, "错误", f"应用程序启动失败: {e}")