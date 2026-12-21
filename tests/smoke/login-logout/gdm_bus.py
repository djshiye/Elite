# SPDX-License-Identifier: Apache-2.0
"""A python-dbusmock template: the little of GDM that GNOME Shell asks for on the system bus. Without a GDM
that gives its version, GNOME builds no lock or login layer at all."""

BUS_NAME = "org.gnome.DisplayManager"
MAIN_OBJ = "/org/gnome/DisplayManager/Manager"
MAIN_IFACE = "org.gnome.DisplayManager.Manager"
SYSTEM_BUS = True


def load(mock, _parameters):
    mock.AddProperty(MAIN_IFACE, "Version", "51.0")
    mock.AddMethods(MAIN_IFACE, [("RegisterSession", "", "", ""), ("RegisterDisplay", "", "", "")])
