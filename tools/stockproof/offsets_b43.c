/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Vị trí trường của b43 cho test T5.6. Biên dịch bằng đúng dòng lệnh của
 * radio_2057.o trong cây backports của bản build. */
#include "b43.h"
#include "phy_n.h"

#define OFF(s, m) const unsigned int s##__##m = offsetof(struct s, m)
#define OFFX(n, s, m) const unsigned int n = offsetof(struct s, m)
OFF(b43_wldev, dev);
OFF(b43_wldev, wl);
OFF(b43_wldev, phy);
OFF(b43_phy, type);
OFF(b43_phy, rev);
OFF(b43_phy, radio_ver);
OFF(b43_phy, radio_rev);
OFF(b43_phy, n);
OFF(b43_phy, chandef);
OFF(b43_phy, ops);
OFF(b43_phy, do_full_init);
OFF(b43_phy_n, ipa2g_on);
OFF(b43_phy_n, ipa5g_on);
OFF(b43_phy_n, txpwrctrl);
OFF(b43_phy_n, tx_pwr_idx);
OFF(ssb_sprom, boardflags_lo);
OFF(ssb_sprom, elna2g);
OFF(ssb_sprom, elna5g);
OFF(b43_wl, hw);
OFF(b43_bus_dev, bus_type);
OFF(b43_bus_dev, bdev);
OFF(b43_bus_dev, chip_id);
OFF(b43_bus_dev, core_rev);
OFF(b43_bus_dev, bus_sprom);
OFF(b43_bus_dev, read16);
OFF(b43_bus_dev, read32);
OFF(b43_bus_dev, write16);
OFF(b43_bus_dev, write32);
OFFX(ieee80211_hw__chan, ieee80211_hw, conf.chandef.chan);
OFFX(ieee80211_hw__width, ieee80211_hw, conf.chandef.width);
OFFX(ieee80211_hw__center_freq1, ieee80211_hw, conf.chandef.center_freq1);
OFF(cfg80211_chan_def, chan);
OFF(cfg80211_chan_def, width);
OFF(cfg80211_chan_def, center_freq1);
OFF(ieee80211_channel, band);
OFF(ieee80211_channel, center_freq);
OFF(ieee80211_channel, hw_value);
OFF(b43_nphy_samples, trigger);
OFF(b43_nphy_samples, mode);
OFF(b43_nphy_samples, pre);
OFF(b43_nphy_samples, post);
OFF(b43_nphy_samples, timeout);
OFF(b43_nphy_samples, buf);
OFF(b43_nphy_samples, size);
OFF(b43_nphy_samples, count);
const unsigned int sz__b43_wldev = sizeof(struct b43_wldev);
const unsigned int sz__b43_phy_n = sizeof(struct b43_phy_n);
const unsigned int sz__ieee80211_hw = sizeof(struct ieee80211_hw);
const unsigned int sz__b43_wl = sizeof(struct b43_wl);
const unsigned int sz__b43_bus_dev = sizeof(struct b43_bus_dev);
const unsigned int sz__ssb_sprom = sizeof(struct ssb_sprom);
const unsigned int sz__b43_nphy_samples = sizeof(struct b43_nphy_samples);
