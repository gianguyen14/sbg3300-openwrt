/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Vị trí trường trong cấu trúc kernel của bản build, dùng cho test T5.
 * Biên dịch bằng đúng dòng lệnh đã dùng cho b53_common.c. */
#include <linux/bcma/bcma.h>
#include <linux/mtd/mtd.h>
#include <linux/mtd/partitions.h>
#include <linux/spi/spi.h>
#include "b53_priv.h"

#define OFF(s, m) const unsigned int s##__##m = offsetof(struct s, m)
#define OFFX(n, s, m) const unsigned int n = offsetof(struct s, m)
OFF(b53_device, ops);
OFF(b53_device, priv);
OFF(b53_device, chip_id);
OFF(spi_transfer, tx_buf);
OFF(spi_transfer, len);
OFF(spi_transfer, transfer_list);
OFF(mtd_info, size);
OFF(mtd_info, erasesize);
OFF(mtd_partition, name);
OFF(mtd_partition, size);
OFF(mtd_partition, offset);
const unsigned int mtd_partition__sizeof = sizeof(struct mtd_partition);
OFF(bcma_device, bus);
OFF(bcma_bus, ops);
OFF(bcma_bus, drv_cc);
OFFX(bcma_bus__chip_id, bcma_bus, chipinfo.id);
OFFX(bcma_bus__chip_rev, bcma_bus, chipinfo.rev);
OFF(bcma_drv_cc, core);
OFFX(bcma_drv_cc__pmu_core, bcma_drv_cc, pmu.core);
OFF(bcma_host_ops, read32);
OFF(bcma_host_ops, write32);
const unsigned int sz__bcma_device = sizeof(struct bcma_device);
const unsigned int sz__bcma_bus = sizeof(struct bcma_bus);
const unsigned int sz__bcma_host_ops = sizeof(struct bcma_host_ops);
