-- SmartParking3 | Mobius 3.0.1 | MySQL 8.4 | Fresh installation
-- https://github.com/IoTKETI/Mobius/blob/79e11be7caa149bad731871720ceb5f36e1718be/mobius/db/mobiusdb.sql
-- Adapted for an empty fiparklab. Parent table first, original indexes and constraints.
-- Views use the caller's privileges. Existing objects are never dropped or replaced.
-- Only the upstream migration ledger is populated. Register the AE and container via oneM2M.
-- /Mobius/FiParking01/telemetry  |  Origin: CFiBridge01

/*
BSD 3-Clause License

Copyright (c) 2018, KETI
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

* Neither the name of the copyright holder nor the names of its
  contributors may be used to endorse or promote products derived from
  this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
*/

CREATE DATABASE `fiparklab`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE `fiparklab`;

SET @sp3_empty = NOT EXISTS (
  SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE()
);

CREATE TABLE `lookup` (
  -- Identifier and name columns (pi, ri, rn, acpi, lbl, sri, spi) are utf8_bin: they compare byte for byte, so a `pi = ri` join needs no collation conversion, and paths differing only in case are distinct resources. cin.pi and sub.pi use the same collation.
  `pi` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `ty` int unsigned NOT NULL,
  `ct` varchar(21) NOT NULL,
  `st` int unsigned NOT NULL,
  `rn` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `lt` varchar(45) NOT NULL,
  `et` varchar(45) NOT NULL,
  `acpi` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `lbl` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `at` varchar(45) NOT NULL,
  `aa` varchar(45) NOT NULL,
  `sri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `spi` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  -- Copies of the CIN's contentSize / contentInfo, read by discovery's sza / szb / cty. The originals are in cin; discovery filters while scanning lookup indexes, and the copies save one cin probe per candidate.
  --
  -- NULL is allowed to distinguish two cases:
  --   not a CIN            there is no contentSize; NULL is correct
  --   not yet backfilled   the value is unknown; NULL expresses that
  -- A default of 0 would be indistinguishable from a real CIN with an empty body.
  --
  -- The read path uses these columns only after the backfill is complete (migrations/012).
  `cs` int DEFAULT NULL,
  `cnf` varchar(45) DEFAULT NULL,
  -- For the discovery skeleton recursion: lets 'not a CIN (ty=4)' be asked as an equality. Inside a MySQL recursive CTE only ref (equality) access uses an index; a plain ty <> 4 would use the index up to pi and filter the rest. VIRTUAL, so it takes no row space. INVISIBLE is required so `select *` resource reads do not return not_cin in the response.
  `not_cin` tinyint unsigned GENERATED ALWAYS AS (`ty` <> 4) VIRTUAL INVISIBLE,
  PRIMARY KEY (`pi`,`ri`,`ty`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  KEY `idx_lookup_ty` (`ty`) USING BTREE,
  -- There is no idx_lookup_ct (ct): every query that filters or sorts lookup by ct also has pi (usually ty), which idx_lookup_pi_ty_ct serves. Existing DBs are aligned by migrations/005 (INVISIBLE) -> 006 (DROP).
  -- sri is the outward resourceID and must be unique (migration 019).
  UNIQUE KEY `idx_lookup_sri_unique` (`sri`),
  KEY `idx_lookup_pi_ty_ct` (`pi`,`ty`,`ct`),
  KEY `idx_lookup_pi_notcin` (`pi`,`not_cin`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `acp` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `pv` longtext NOT NULL,
  `pvs` longtext NOT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `acp_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `acp_audit` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `ts` varchar(21) NOT NULL,
  `op` varchar(16) NOT NULL,
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `ty` int unsigned NOT NULL,
  `origin` varchar(45) DEFAULT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin DEFAULT NULL,
  `before_val` text,
  `after_val` text,
  PRIMARY KEY (`id`),
  KEY `idx_acp_audit_ri` (`ri`),
  KEY `idx_acp_audit_ts` (`ts`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `ae` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `apn` varchar(45) NOT NULL,
  `api` varchar(45) NOT NULL,
  `aei` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `poa` varchar(200) NOT NULL,
  `or` varchar(45) NOT NULL,
  `rr` varchar(45) NOT NULL,
  `nl` varchar(45) NOT NULL,
  `csz` varchar(45) DEFAULT NULL,
  `srv` varchar(45) DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `path_UNIQUE` (`ri`),
  UNIQUE KEY `aei_UNIQUE` (`aei`),
  CONSTRAINT `ae_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `cb` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `cst` varchar(45) NOT NULL,
  `csi` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `srt` varchar(255) NOT NULL,
  `poa` varchar(200) NOT NULL,
  `nl` varchar(45) NOT NULL,
  `ncp` varchar(45) NOT NULL,
  `srv` varchar(45) DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `path_UNIQUE` (`ri`),
  CONSTRAINT `cb_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `cin` (
  `pi` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `cs` int NOT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `cnf` varchar(45) NOT NULL,
  `or` varchar(45) NOT NULL,
  `con` longtext NOT NULL,
  PRIMARY KEY (`ri`,`pi`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  KEY `cin_ri_idx` (`pi`,`ri`,`cs`),
  CONSTRAINT `cin_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `cnt` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `mni` bigint unsigned NOT NULL,
  `mbs` bigint unsigned NOT NULL,
  `mia` int unsigned NOT NULL,
  `cni` bigint unsigned NOT NULL,
  `cbs` bigint unsigned NOT NULL,
  `li` varchar(45) NOT NULL,
  `or` varchar(45) NOT NULL,
  `disr` varchar(45) DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `resourceid_UNIQUE` (`ri`),
  CONSTRAINT `cnt_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `csr` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `cst` varchar(45) NOT NULL,
  `poa` varchar(200) NOT NULL,
  `cb` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `csi` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `mei` varchar(45) NOT NULL,
  `tri` varchar(45) NOT NULL,
  `rr` varchar(45) NOT NULL,
  `nl` varchar(45) NOT NULL,
  `srv` varchar(45) DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  KEY `csr_ri_idx` (`ri`),
  CONSTRAINT `csr_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `fcnt` (
  `ri` varchar(200) COLLATE utf8_bin NOT NULL,
  `cnd` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `lock` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `lvl` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `curT0` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `colSn` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `powerSe` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `sus` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `red` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `green` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `blue` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `brigs` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  `cr` varchar(45) COLLATE utf8_bin DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `fcnt_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8 COLLATE=utf8_bin COMMENT='	';

CREATE TABLE `grp` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `mt` varchar(45) NOT NULL,
  `cnm` varchar(45) NOT NULL,
  `mnm` varchar(45) NOT NULL,
  `mid` mediumtext NOT NULL,
  `macp` mediumtext NOT NULL,
  `mtv` varchar(45) NOT NULL,
  `csy` varchar(45) NOT NULL,
  `gn` varchar(45) NOT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `grp_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `hit` (
  `ct` varchar(15) NOT NULL,
  `http` int DEFAULT NULL,
  `mqtt` int DEFAULT NULL,
  `coap` int DEFAULT NULL,
  `ws` int DEFAULT NULL,
  PRIMARY KEY (`ct`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `lcp` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `los` varchar(45) NOT NULL,
  `lou` varchar(45) NOT NULL,
  `lot` varchar(45) NOT NULL,
  `lor` varchar(45) NOT NULL,
  `loi` varchar(45) NOT NULL,
  `lon` varchar(45) NOT NULL,
  `lost` varchar(45) NOT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `lcp_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `mgo` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `mgd` varchar(45) DEFAULT NULL,
  `objs` varchar(45) DEFAULT NULL,
  `obps` varchar(45) DEFAULT NULL,
  `dc` varchar(45) DEFAULT NULL,
  `vr` varchar(45) DEFAULT NULL,
  `fwnnam` varchar(45) DEFAULT NULL,
  `url` varchar(45) DEFAULT NULL,
  `ud` varchar(45) DEFAULT NULL,
  `uds` varchar(45) DEFAULT NULL,
  `btl` varchar(45) DEFAULT NULL,
  `bts` varchar(45) DEFAULT NULL,
  `dbl` varchar(45) DEFAULT NULL,
  `man` varchar(45) DEFAULT NULL,
  `mod` varchar(45) DEFAULT NULL,
  `dty` varchar(45) DEFAULT NULL,
  `fwv` varchar(45) DEFAULT NULL,
  `swv` varchar(45) DEFAULT NULL,
  `hwv` varchar(45) DEFAULT NULL,
  `can` varchar(45) DEFAULT NULL,
  `att` varchar(45) DEFAULT NULL,
  `cas` varchar(45) DEFAULT NULL,
  `cus` varchar(45) DEFAULT NULL,
  `ena` varchar(45) DEFAULT NULL,
  `dis` varchar(45) DEFAULT NULL,
  `rbo` varchar(45) DEFAULT NULL,
  `far` varchar(45) DEFAULT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `mgo_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `mms` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `sid` varchar(45) DEFAULT NULL,
  `soid` varchar(45) DEFAULT NULL,
  `stid` varchar(45) DEFAULT NULL,
  `asd` varchar(45) DEFAULT NULL,
  `osd` varchar(45) DEFAULT NULL,
  `sst` varchar(45) DEFAULT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `mms_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `nod` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `ni` varchar(45) NOT NULL,
  `hcl` varchar(45) DEFAULT NULL,
  `mgca` varchar(45) DEFAULT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `nod_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `schema_migrations` (
  `id` varchar(160) NOT NULL,
  `applied_at` varchar(21) NOT NULL,
  `duration_ms` int DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `smd` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin DEFAULT NULL,
  `dsp` longtext,
  `or` mediumtext,
  `soe` varchar(200) DEFAULT NULL,
  `rels` varchar(400) DEFAULT NULL,
  `dcrp` longtext,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  CONSTRAINT `sd_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `sri` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `sri` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  PRIMARY KEY (`ri`,`sri`),
  UNIQUE KEY `ri_UNIQUE` (`ri`),
  KEY `idx_sri_sri` (`sri`),
  CONSTRAINT `sri_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE TABLE `sub` (
  `ri` varchar(200) CHARACTER SET utf8 COLLATE utf8_bin NOT NULL,
  `pi` varchar(400) CHARACTER SET utf8 COLLATE utf8_bin DEFAULT NULL,
  `enc` text,
  `exc` varchar(45) DEFAULT NULL,
  `nu` text,
  `gpi` varchar(45) DEFAULT NULL,
  `nfu` varchar(45) DEFAULT NULL,
  `bn` varchar(45) DEFAULT NULL,
  `rl` varchar(45) DEFAULT NULL,
  `psn` varchar(45) DEFAULT NULL,
  `pn` varchar(45) DEFAULT NULL,
  `nsp` varchar(45) DEFAULT NULL,
  `ln` varchar(45) DEFAULT NULL,
  `nct` varchar(45) DEFAULT NULL,
  `nec` varchar(45) DEFAULT NULL,
  `cr` varchar(45) CHARACTER SET utf8 COLLATE utf8_bin DEFAULT NULL,
  `su` varchar(45) DEFAULT NULL,
  PRIMARY KEY (`ri`),
  UNIQUE KEY `resourceid_UNIQUE` (`ri`),
  KEY `idx_sub_pi` (`pi`),
  CONSTRAINT `sub_ri` FOREIGN KEY (`ri`) REFERENCES `lookup` (`ri`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8;

CREATE SQL SECURITY INVOKER VIEW `cur_info` AS
select count(0) AS `count(*)`,sum(`cin`.`cs`) AS `sum(cs)` from `cin` where (`cin`.`pi` = '/Mobius/ae-edu1/cnt-co2');

CREATE SQL SECURITY INVOKER VIEW `cur_info2` AS
select count(0) AS `count(*)`,sum(`cin`.`cs`) AS `sum(cs)` from `cin` where (`cin`.`pi` = '/Mobius/UTM_01/GCS_Data');

CREATE SQL SECURITY INVOKER VIEW `cur_info3` AS
select count(0) AS `count(*)` from `lookup`;

-- Mobius 3.0.1 applies 010-server-durability at its first start.
INSERT INTO `schema_migrations` (`id`, `applied_at`, `duration_ms`)
SELECT m.`id`, m.`applied_at`, NULL
FROM (
  SELECT '001-lookup-pi-ty-ct-index' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '002-drop-lookup-pi-index' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '003-drop-req-table' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '004-lookup-pi-notcin-index' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '005-lookup-ct-index-invisible' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '006-drop-lookup-ct-index' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '007-acp-audit-table' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '008-drop-tm-tr-tables' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '009-widen-cb-srt' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '011-lookup-cin-attrs' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '012-lookup-cin-attrs-filled' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '013-sub-pi-index' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '014-sub-widen-nu-enc' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '015-drop-lookup-subl' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '016-drop-orphan-csr-lookup' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '017-dedupe-lookup-sri' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '018-id-columns-collation-bin' AS `id`, '20260906T000000' AS `applied_at`
  UNION ALL
  SELECT '019-lookup-sri-unique' AS `id`, '20260906T000000' AS `applied_at`
) AS m
WHERE @sp3_empty = 1;
SET @sp3_empty = NULL;
