/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Vị trí trường trong cấu trúc kernel của bản build, dùng cho test T5.
 * Biên dịch bằng đúng dòng lệnh đã dùng cho b53_common.c. */
#include <linux/mtd/mtd.h>
#include <linux/mtd/partitions.h>
#include <linux/spi/spi.h>
#include "b53_priv.h"

#define OFF(s, m) const unsigned int s##__##m = offsetof(struct s, m)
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
