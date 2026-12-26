/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Vị trí trường trong driver brcmnand của bản build, dùng cho test T3.8.
 * Biên dịch bằng đúng dòng lệnh đã dùng cho brcmnand.c. */
#include "brcmnand.c"

#define OFF(n, t, m) const unsigned int n = offsetof(struct t, m)
OFF(host_chip, brcmnand_host, chip);
OFF(host_ctrl, brcmnand_host, ctrl);
OFF(host_marker, brcmnand_host, cfe_cleanmarker);
OFF(host_sas, brcmnand_host, hwcfg.spare_area_size);
OFF(chip_priv, nand_chip, priv);
OFF(chip_mtd, nand_chip, base.mtd);
OFF(mtd_writesize, mtd_info, writesize);
OFF(mtd_oobsize, mtd_info, oobsize);
OFF(mtd_erasesize, mtd_info, erasesize);
OFF(ctrl_base, brcmnand_controller, nand_base);
OFF(ctrl_fc, brcmnand_controller, nand_fc);
OFF(ctrl_regs, brcmnand_controller, reg_offsets);
OFF(ctrl_max_oob, brcmnand_controller, max_oob);
OFF(ctrl_version, brcmnand_controller, nand_version);
