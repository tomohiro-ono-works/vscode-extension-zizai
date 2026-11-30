"""A single-selection connector dropdown with optional SVG decorations."""
from base64 import b64encode
from functools import partial
from html import escape

import ipywidgets as widgets
from ipywidgets.widgets.widget_description import DescriptionWidget
from traitlets import TraitError, Unicode, validate


class ConnectorDropdown(widgets.VBox, DescriptionWidget):
    value = Unicode(default_value=None, allow_none=True)

    def __init__(self, description, options, icons, *, layout):
        self.options = tuple(options)
        self._labels = {key: label for label, key in self.options}
        self._classes = {key: f'zizai-connector-choice-{i}' for i, key in enumerate(self._labels)}
        self._buttons = {}
        for key, label in self._labels.items():
            button = widgets.Button(description=label, tooltip=label, layout=widgets.Layout(width='100%'))
            button.add_class('zizai-connector-option')
            button.add_class(self._classes[key])
            button.on_click(partial(self._choose, key))
            self._buttons[key] = button

        self.heading = widgets.HTML(escape(description))
        self.heading.add_class('widget-label')
        self.toggle = widgets.ToggleButton(layout=widgets.Layout(width='100%'))
        self.toggle.add_class('zizai-connector-trigger')
        self.menu = widgets.VBox(tuple(self._buttons.values()), layout=widgets.Layout(display='none'))
        self.menu.add_class('zizai-connector-options')
        self.styles = widgets.HTML(layout=widgets.Layout(display='none'))
        super().__init__((self.styles, self.heading, self.toggle, self.menu), description=description, layout=layout)
        scope = f'zizai-connector-picker-{self.model_id}'
        self.add_class(scope)
        rules = []
        for key, data in icons.items():
            encoded = b64encode(data).decode('ascii')
            rules.append(f'.{scope} .{self._classes[key]} {{ '
                         f'--zizai-connector-icon: url("data:image/svg+xml;base64,{encoded}"); }}')
        self.styles.value = '<style>' + '\n'.join(rules) + '</style>'

        self.observe(self._show_selection, names='value')
        self.toggle.observe(self._show_menu, names='value')
        self._show_selection({'old': None, 'new': None})

    @validate('value')
    def _validate_value(self, change):
        if change['value'] not in self._labels:
            raise TraitError('一覧からコネクタを選択してください。')
        return change['value']

    def _choose(self, key, _button):
        self.toggle.value = False
        self.value = key

    def _show_menu(self, change):
        is_open = change['new']
        self.menu.layout.display = '' if is_open else 'none'
        if is_open:
            self.toggle.add_class('zizai-connector-trigger-open')
        else:
            self.toggle.remove_class('zizai-connector-trigger-open')

    def _show_selection(self, change):
        old, new = change['old'], change['new']
        self.toggle.remove_class(self._classes[old])
        self._buttons[old].remove_class('zizai-connector-option-selected')
        self.toggle.add_class(self._classes[new])
        self._buttons[new].add_class('zizai-connector-option-selected')
        self.toggle.description = self._labels[new]
        self.toggle.tooltip = f'{self.description} — {self._labels[new]}'

    def close(self):
        if getattr(self, 'comm', None) is not None:
            self.toggle.unobserve(self._show_menu, names='value')
            for child in (*self.children, *self.menu.children):
                child.close()
        super().close()
