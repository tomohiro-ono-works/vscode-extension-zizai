"""A shared dropdown whose options are ordinary Notebook checkboxes."""
from html import escape

import ipywidgets as widgets
from ipywidgets.widgets.widget_description import DescriptionWidget
from traitlets import TraitError, Tuple, validate


class CheckboxDropdown(widgets.VBox, DescriptionWidget):
    value = Tuple()

    def __init__(self, description, choices, *, value=(), inline=True):
        self._labels = dict(choices)
        self._syncing_checks = False
        self.heading = widgets.HTML()
        self.heading.add_class('widget-label')
        self.heading.add_class('zizai-column-picker-label')
        self.toggle = widgets.ToggleButton(
            icon='chevron-down', disabled=not self._labels, layout=widgets.Layout(width='100%'),
        )
        self.toggle.add_class('zizai-column-picker-toggle')
        self.menu = widgets.VBox(layout=widgets.Layout(width='100%', display='none'))
        self.menu.add_class('zizai-column-picker-options')
        children = (self.heading, self.toggle, self.menu) if inline else (self.heading, self.toggle)
        super().__init__(children, description=description, value=value)
        self.add_class('zizai-column-picker')
        self.observe(self._show_label, names=['description', 'description_allow_html'])
        self.observe(self._show_selection, names='value')
        self.toggle.observe(self._show_menu, names='value')
        self._show_label()
        self._show_selection()

    @property
    def options(self):
        return tuple(self._labels)

    @property
    def disabled(self):
        return self.toggle.disabled

    @validate('value')
    def _validate_value(self, change):
        choices = change['value']
        if len(set(choices)) != len(choices) or not set(choices) <= self._labels.keys():
            raise TraitError('候補から重複なく選択してください。')
        return choices

    def _show_label(self, _change=None):
        self.heading.value = self.description if self.description_allow_html else escape(self.description)

    def _show_menu(self, change):
        is_open = change['new']
        if is_open and not self.menu.children:
            boxes = [widgets.Checkbox(description=label, indent=False, value=key in self.value,
                                      layout=widgets.Layout(width='100%'))
                     for key, label in self._labels.items()]
            for box in boxes:
                box.observe(self._checked, names='value')
            self.menu.children = tuple(boxes)
        if is_open:
            self.add_class('zizai-column-picker-open')
        else:
            self.remove_class('zizai-column-picker-open')
        self.menu.layout.display = '' if is_open else 'none'
        self.toggle.icon = 'chevron-up' if is_open else 'chevron-down'

    def _checked(self, _change):
        if not self._syncing_checks:
            self.value = tuple(key for key, box in zip(self._labels, self.menu.children) if box.value)

    def _show_selection(self, _change=None):
        labels = [self._labels[key] for key in self.value]
        if len(labels) == 1:
            self.toggle.description = labels[0]
        elif labels:
            self.toggle.description = f'{len(labels)}件を選択'
        else:
            self.toggle.description = '候補がありません' if self.disabled else '選択してください'
        self.toggle.tooltip = '、'.join(labels) if labels else self.toggle.description
        self._syncing_checks = True
        try:
            for key, box in zip(self._labels, self.menu.children):
                box.value = key in self.value
        finally:
            self._syncing_checks = False

    def close(self):
        if getattr(self, 'comm', None) is not None:
            self.toggle.unobserve(self._show_menu, names='value')
            for box in self.menu.children:
                box.unobserve(self._checked, names='value')
                box.close()
            for child in (self.heading, self.menu, self.toggle):
                child.close()
        super().close()
