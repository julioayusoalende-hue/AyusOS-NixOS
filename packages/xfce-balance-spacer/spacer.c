/* SPDX-License-Identifier: GPL-3.0-or-later
 * AyusOS: fixed, transparent compensation for the default Xfce panel.
 * Uses panel size/orientation signals; no task discovery or polling.
 */
#include <gtk/gtk.h>
#include <libxfce4panel/libxfce4panel.h>
#include <xfconf/xfconf.h>

#define WIDTH_DEFAULT 190
#define WIDTH_MAX 352

static gint
scaled_width (gint width_at_44, gint size)
{
    /* Bound the user preference and panel input before multiplying. */
    gint width = CLAMP (width_at_44, 0, WIDTH_MAX);
    return MAX (1, (width * CLAMP (size, 1, 256) + 22) / 44);
}

static gboolean
resize_spacer (XfcePanelPlugin *plugin, gint size, gpointer data)
{
    (void) data;
    XfconfChannel *channel = g_object_get_data (G_OBJECT (plugin), "balance-channel");
    const gchar *property = g_object_get_data (G_OBJECT (plugin), "balance-property");
    gint width_at_44 = channel ? xfconf_channel_get_int (channel, property, WIDTH_DEFAULT)
                              : WIDTH_DEFAULT;
    gint width = scaled_width (width_at_44, size);

    if (xfce_panel_plugin_get_orientation (plugin) == GTK_ORIENTATION_HORIZONTAL)
        gtk_widget_set_size_request (GTK_WIDGET (plugin), width, size);
    else
        gtk_widget_set_size_request (GTK_WIDGET (plugin), size, width);
    return TRUE;
}

static void
orientation_changed (XfcePanelPlugin *plugin, GtkOrientation orientation, gpointer data)
{
    (void) orientation;
    (void) data;
    resize_spacer (plugin, xfce_panel_plugin_get_size (plugin), NULL);
}

static void
property_changed (XfconfChannel *channel, const gchar *property, const GValue *value,
                  XfcePanelPlugin *plugin)
{
    (void) channel;
    (void) value;
    if (g_strcmp0 (property, g_object_get_data (G_OBJECT (plugin), "balance-property")) == 0)
        resize_spacer (plugin, xfce_panel_plugin_get_size (plugin), NULL);
}

static void
channel_free (gpointer data)
{
    g_object_unref (data);
    xfconf_shutdown ();
}

static void
construct_spacer (XfcePanelPlugin *plugin)
{
    /* If xfconf is unavailable, the spacer still uses the default width. */
    if (xfconf_init (NULL)) {
        XfconfChannel *channel = xfconf_channel_new ("xfce4-panel");
        gchar *property = g_strconcat (xfce_panel_plugin_get_property_base (plugin),
                                       "/width-at-44", NULL);
        g_object_set_data_full (G_OBJECT (plugin), "balance-property", property, g_free);
        g_object_set_data_full (G_OBJECT (plugin), "balance-channel", channel, channel_free);
        g_signal_connect_object (channel, "property-changed",
                                 G_CALLBACK (property_changed), plugin, 0);
    }
    xfce_panel_plugin_set_expand (plugin, FALSE);
    xfce_panel_plugin_set_small (plugin, FALSE);
    g_signal_connect (plugin, "size-changed", G_CALLBACK (resize_spacer), NULL);
    g_signal_connect (plugin, "orientation-changed", G_CALLBACK (orientation_changed), NULL);
    resize_spacer (plugin, xfce_panel_plugin_get_size (plugin), NULL);
}

XFCE_PANEL_PLUGIN_REGISTER (construct_spacer)
