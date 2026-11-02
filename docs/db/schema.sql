
/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

CREATE DATABASE /*!32312 IF NOT EXISTS*/ `zhisu` /*!40100 DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci */ /*!80016 DEFAULT ENCRYPTION='N' */;

USE `zhisu`;
DROP TABLE IF EXISTS `ai_badcase`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ai_badcase` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `message_id` bigint unsigned DEFAULT NULL,
  `question` varchar(1000) NOT NULL,
  `wrong_answer` text,
  `expected_answer` text,
  `reason_type` varchar(32) DEFAULT NULL,
  `handler` varchar(64) DEFAULT NULL,
  `status` smallint NOT NULL COMMENT '0待处理 1处理中 2已修复 3忽略',
  `solution` varchar(1000) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  KEY `message_id` (`message_id`),
  CONSTRAINT `ai_badcase_ibfk_1` FOREIGN KEY (`message_id`) REFERENCES `ai_message` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `ai_conversation`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ai_conversation` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned NOT NULL,
  `title` varchar(200) DEFAULT NULL,
  `role_snapshot` varchar(32) DEFAULT NULL,
  `message_count` int NOT NULL,
  `last_message_time` datetime(3) DEFAULT NULL,
  `status` smallint NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `ai_conversation_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `sys_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `ai_hot_question`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ai_hot_question` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `question` varchar(500) NOT NULL,
  `hit_count` int NOT NULL,
  `category` varchar(64) DEFAULT NULL,
  `sort` int NOT NULL,
  `status` smallint NOT NULL,
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `ai_message`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ai_message` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `conversation_id` bigint unsigned NOT NULL,
  `user_id` bigint unsigned NOT NULL,
  `role` varchar(16) NOT NULL,
  `content` text NOT NULL,
  `intent` varchar(32) DEFAULT NULL,
  `model` varchar(64) DEFAULT NULL,
  `prompt_tokens` int DEFAULT NULL,
  `completion_tokens` int DEFAULT NULL,
  `total_tokens` int DEFAULT NULL,
  `first_token_ms` int DEFAULT NULL,
  `total_cost_ms` int DEFAULT NULL,
  `is_cached` tinyint(1) NOT NULL,
  `feedback` smallint DEFAULT NULL,
  `feedback_text` varchar(500) DEFAULT NULL,
  `error_msg` varchar(500) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  KEY `conversation_id` (`conversation_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `ai_message_ibfk_1` FOREIGN KEY (`conversation_id`) REFERENCES `ai_conversation` (`id`),
  CONSTRAINT `ai_message_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `sys_user` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `ai_message_ref`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ai_message_ref` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `message_id` bigint unsigned NOT NULL,
  `doc_id` bigint unsigned NOT NULL,
  `chunk_id` bigint unsigned NOT NULL,
  `doc_title` varchar(255) DEFAULT NULL,
  `section_title` varchar(255) DEFAULT NULL,
  `score` decimal(8,4) DEFAULT NULL,
  `snippet` varchar(1000) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `message_id` (`message_id`),
  KEY `doc_id` (`doc_id`),
  KEY `chunk_id` (`chunk_id`),
  CONSTRAINT `ai_message_ref_ibfk_1` FOREIGN KEY (`message_id`) REFERENCES `ai_message` (`id`),
  CONSTRAINT `ai_message_ref_ibfk_2` FOREIGN KEY (`doc_id`) REFERENCES `kb_document` (`id`),
  CONSTRAINT `ai_message_ref_ibfk_3` FOREIGN KEY (`chunk_id`) REFERENCES `kb_chunk` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `class_info`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `class_info` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `college_id` bigint unsigned NOT NULL,
  `class_code` varchar(32) NOT NULL,
  `class_name` varchar(128) NOT NULL,
  `grade` varchar(16) DEFAULT NULL,
  `advisor_id` bigint unsigned DEFAULT NULL COMMENT '辅导员 user_id',
  `status` smallint NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `college_id` (`college_id`),
  CONSTRAINT `class_info_ibfk_1` FOREIGN KEY (`college_id`) REFERENCES `college` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `college`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `college` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `college_code` varchar(32) NOT NULL,
  `college_name` varchar(128) NOT NULL,
  `leader_id` bigint unsigned DEFAULT NULL COMMENT '负责人教师 user_id',
  `status` smallint NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `dorm_assignment`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `dorm_assignment` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `student_id` bigint unsigned NOT NULL,
  `building_id` bigint unsigned NOT NULL,
  `room_id` bigint unsigned NOT NULL,
  `bed_id` bigint unsigned NOT NULL,
  `assign_type` smallint NOT NULL COMMENT '1新生入住 2调宿 3临时',
  `check_in_date` date NOT NULL,
  `check_out_date` date DEFAULT NULL,
  `status` smallint NOT NULL COMMENT '1在住 2退宿 3作废',
  `source_ticket_id` bigint unsigned DEFAULT NULL,
  `operator_id` bigint unsigned DEFAULT NULL,
  `remark` varchar(500) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `student_id` (`student_id`),
  KEY `building_id` (`building_id`),
  KEY `room_id` (`room_id`),
  KEY `bed_id` (`bed_id`),
  CONSTRAINT `dorm_assignment_ibfk_1` FOREIGN KEY (`student_id`) REFERENCES `sys_user` (`id`),
  CONSTRAINT `dorm_assignment_ibfk_2` FOREIGN KEY (`building_id`) REFERENCES `dorm_building` (`id`),
  CONSTRAINT `dorm_assignment_ibfk_3` FOREIGN KEY (`room_id`) REFERENCES `dorm_room` (`id`),
  CONSTRAINT `dorm_assignment_ibfk_4` FOREIGN KEY (`bed_id`) REFERENCES `dorm_bed` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `dorm_bed`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `dorm_bed` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `room_id` bigint unsigned NOT NULL,
  `bed_no` varchar(16) NOT NULL,
  `status` smallint NOT NULL COMMENT '1空闲 2占用 3维修 4锁定',
  `student_id` bigint unsigned DEFAULT NULL COMMENT '占用学生 user_id',
  `remark` varchar(255) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `room_id` (`room_id`),
  KEY `student_id` (`student_id`),
  CONSTRAINT `dorm_bed_ibfk_1` FOREIGN KEY (`room_id`) REFERENCES `dorm_room` (`id`),
  CONSTRAINT `dorm_bed_ibfk_2` FOREIGN KEY (`student_id`) REFERENCES `sys_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `dorm_building`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `dorm_building` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `building_code` varchar(32) NOT NULL,
  `building_name` varchar(128) NOT NULL,
  `campus` varchar(64) DEFAULT NULL,
  `gender_type` smallint NOT NULL COMMENT '0不限 1男 2女',
  `floor_count` smallint NOT NULL,
  `room_count` int NOT NULL,
  `bed_count` int NOT NULL,
  `free_bed_count` int NOT NULL,
  `lng` decimal(10,7) DEFAULT NULL COMMENT '经度（地图点位）',
  `lat` decimal(10,7) DEFAULT NULL COMMENT '纬度',
  `address` varchar(255) DEFAULT NULL,
  `facilities` json DEFAULT NULL COMMENT '["电梯","热水器","独卫"]',
  `cover_image` varchar(255) DEFAULT NULL,
  `intro` text,
  `manager_id` bigint unsigned DEFAULT NULL COMMENT '宿管负责人 user_id',
  `status` smallint NOT NULL COMMENT '1开放 0关闭',
  `create_by` bigint unsigned DEFAULT NULL,
  `update_by` bigint unsigned DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `dorm_room`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `dorm_room` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `building_id` bigint unsigned NOT NULL,
  `room_no` varchar(32) NOT NULL,
  `floor` smallint NOT NULL,
  `room_type` smallint NOT NULL COMMENT '2两人间 4四人间 6六人 8八人',
  `bed_total` int NOT NULL,
  `bed_used` int NOT NULL,
  `gender_type` smallint NOT NULL,
  `status` smallint NOT NULL COMMENT '1可分配 2已满 3维修 4锁定',
  `has_aircon` tinyint(1) NOT NULL,
  `has_bathroom` tinyint(1) NOT NULL,
  `remark` varchar(255) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `building_id` (`building_id`),
  CONSTRAINT `dorm_room_ibfk_1` FOREIGN KEY (`building_id`) REFERENCES `dorm_building` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `kb_category`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `kb_category` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `parent_id` bigint unsigned NOT NULL,
  `name` varchar(128) NOT NULL,
  `code` varchar(64) NOT NULL,
  `sort` int NOT NULL,
  `status` smallint NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `kb_chunk`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `kb_chunk` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `doc_id` bigint unsigned NOT NULL,
  `chunk_index` int NOT NULL,
  `content` text NOT NULL,
  `token_count` int DEFAULT NULL,
  `char_count` int DEFAULT NULL,
  `vector_id` varchar(64) DEFAULT NULL,
  `section_title` varchar(255) DEFAULT NULL,
  `page_no` int DEFAULT NULL,
  `audience` varchar(64) DEFAULT NULL,
  `status` smallint NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `doc_id` (`doc_id`),
  CONSTRAINT `kb_chunk_ibfk_1` FOREIGN KEY (`doc_id`) REFERENCES `kb_document` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `kb_document`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `kb_document` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `category_id` bigint unsigned NOT NULL,
  `title` varchar(255) NOT NULL,
  `source_type` smallint NOT NULL COMMENT '1文件 2录入 3URL',
  `file_type` varchar(32) DEFAULT NULL,
  `file_url` varchar(512) DEFAULT NULL,
  `file_size` int DEFAULT NULL,
  `content` text,
  `version` varchar(32) NOT NULL,
  `effective_date` date DEFAULT NULL,
  `audience` varchar(64) NOT NULL,
  `building_scope` json DEFAULT NULL,
  `index_status` smallint NOT NULL COMMENT '0未 1中 2已 3失败',
  `chunk_count` int NOT NULL,
  `last_index_time` datetime(3) DEFAULT NULL,
  `index_error` varchar(500) DEFAULT NULL,
  `status` smallint NOT NULL,
  `uploader_id` bigint unsigned DEFAULT NULL,
  `create_by` bigint unsigned DEFAULT NULL,
  `update_by` bigint unsigned DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `category_id` (`category_id`),
  CONSTRAINT `kb_document_ibfk_1` FOREIGN KEY (`category_id`) REFERENCES `kb_category` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `msg_reply`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `msg_reply` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `thread_id` bigint unsigned NOT NULL,
  `parent_id` bigint unsigned DEFAULT NULL,
  `content` text NOT NULL,
  `replier_id` bigint unsigned NOT NULL,
  `replier_name` varchar(64) DEFAULT NULL,
  `replier_role` varchar(32) DEFAULT NULL,
  `is_official` tinyint(1) NOT NULL,
  `attachments` json DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `thread_id` (`thread_id`),
  KEY `replier_id` (`replier_id`),
  CONSTRAINT `msg_reply_ibfk_1` FOREIGN KEY (`thread_id`) REFERENCES `msg_thread` (`id`),
  CONSTRAINT `msg_reply_ibfk_2` FOREIGN KEY (`replier_id`) REFERENCES `sys_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `msg_thread`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `msg_thread` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `thread_no` varchar(32) NOT NULL,
  `title` varchar(200) NOT NULL,
  `content` text NOT NULL,
  `category` smallint NOT NULL,
  `publisher_id` bigint unsigned NOT NULL,
  `publisher_name` varchar(64) DEFAULT NULL,
  `handler_id` bigint unsigned DEFAULT NULL,
  `status` smallint NOT NULL COMMENT '1待处理 2处理中 3办结 4关闭',
  `is_urgent` tinyint(1) NOT NULL,
  `is_public` tinyint(1) NOT NULL,
  `last_reply_time` datetime(3) DEFAULT NULL,
  `reply_count` int NOT NULL,
  `close_time` datetime(3) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `publisher_id` (`publisher_id`),
  CONSTRAINT `msg_thread_ibfk_1` FOREIGN KEY (`publisher_id`) REFERENCES `sys_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `notice`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `notice` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `title` varchar(200) NOT NULL,
  `content` text NOT NULL,
  `notice_type` smallint NOT NULL COMMENT '1通知 2公告 3警示',
  `target_role` varchar(128) DEFAULT NULL,
  `target_building` json DEFAULT NULL,
  `is_top` tinyint(1) NOT NULL,
  `publish_status` smallint NOT NULL COMMENT '1草稿 2发布 3下架',
  `publisher_id` bigint unsigned DEFAULT NULL,
  `publisher_name` varchar(64) DEFAULT NULL,
  `publish_time` datetime(3) DEFAULT NULL,
  `expire_time` datetime(3) DEFAULT NULL,
  `read_count` int NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `notification`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `notification` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned NOT NULL,
  `event_type` varchar(64) NOT NULL,
  `title` varchar(200) NOT NULL,
  `content` varchar(1000) DEFAULT NULL,
  `biz_type` varchar(32) DEFAULT NULL,
  `biz_id` bigint unsigned DEFAULT NULL,
  `channel` varchar(64) DEFAULT NULL,
  `is_read` tinyint(1) NOT NULL,
  `read_time` datetime(3) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `notification_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `sys_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `student_profile`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `student_profile` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned NOT NULL,
  `student_no` varchar(32) NOT NULL,
  `id_card_no` varchar(64) DEFAULT NULL,
  `college_id` bigint unsigned DEFAULT NULL,
  `class_id` bigint unsigned DEFAULT NULL,
  `grade` varchar(16) DEFAULT NULL,
  `major` varchar(128) DEFAULT NULL,
  `enroll_date` date DEFAULT NULL,
  `birthday` date DEFAULT NULL,
  `political_status` varchar(32) DEFAULT NULL,
  `native_place` varchar(128) DEFAULT NULL,
  `address` varchar(255) DEFAULT NULL,
  `emergency_contact` varchar(64) DEFAULT NULL,
  `emergency_mobile` varchar(32) DEFAULT NULL,
  `dorm_status` smallint NOT NULL COMMENT '0未住 1在住 2退宿 3校外',
  `remark` varchar(500) DEFAULT NULL,
  `create_by` bigint unsigned DEFAULT NULL,
  `update_by` bigint unsigned DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  KEY `college_id` (`college_id`),
  KEY `class_id` (`class_id`),
  CONSTRAINT `student_profile_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `sys_user` (`id`),
  CONSTRAINT `student_profile_ibfk_2` FOREIGN KEY (`college_id`) REFERENCES `college` (`id`),
  CONSTRAINT `student_profile_ibfk_3` FOREIGN KEY (`class_id`) REFERENCES `class_info` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_config`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_config` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `config_key` varchar(128) NOT NULL COMMENT '如 util.water.price',
  `config_value` text COMMENT '值（JSON 或字符串）',
  `config_name` varchar(128) DEFAULT NULL,
  `group_name` varchar(64) DEFAULT NULL COMMENT 'utility/ai/system',
  `remark` varchar(255) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_dict`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_dict` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `dict_type` varchar(64) NOT NULL,
  `dict_code` varchar(64) NOT NULL,
  `dict_label` varchar(128) NOT NULL,
  `dict_value` varchar(64) DEFAULT NULL,
  `sort` int NOT NULL,
  `status` smallint NOT NULL,
  `remark` varchar(255) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_file`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_file` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `biz_type` varchar(32) NOT NULL COMMENT 'ticket/message/kb/notice/avatar',
  `biz_id` bigint unsigned DEFAULT NULL,
  `file_name` varchar(255) NOT NULL,
  `file_url` varchar(512) NOT NULL,
  `file_size` int DEFAULT NULL,
  `file_type` varchar(64) DEFAULT NULL,
  `uploader_id` bigint unsigned DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_login_log`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_login_log` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned DEFAULT NULL,
  `username` varchar(64) DEFAULT NULL,
  `login_ip` varchar(64) DEFAULT NULL,
  `login_location` varchar(128) DEFAULT NULL,
  `browser` varchar(128) DEFAULT NULL,
  `os` varchar(128) DEFAULT NULL,
  `status` smallint NOT NULL COMMENT '1成功 0失败',
  `fail_reason` varchar(255) DEFAULT NULL,
  `login_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=23 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_operation_log`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_operation_log` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned DEFAULT NULL,
  `username` varchar(64) DEFAULT NULL,
  `module` varchar(64) DEFAULT NULL,
  `operation` varchar(128) DEFAULT NULL,
  `req_method` varchar(255) DEFAULT NULL,
  `req_params` json DEFAULT NULL,
  `before_value` json DEFAULT NULL,
  `after_value` json DEFAULT NULL,
  `ip` varchar(64) DEFAULT NULL,
  `cost_ms` int DEFAULT NULL,
  `status` smallint NOT NULL,
  `error_msg` varchar(500) DEFAULT NULL,
  `trace_id` varchar(64) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_permission`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_permission` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `perm_code` varchar(128) NOT NULL COMMENT '资源:操作，如 ticket:approve',
  `perm_name` varchar(128) NOT NULL,
  `module` varchar(64) NOT NULL COMMENT 'auth/dorm/ticket/utility/msg/kb/ai/sys',
  `perm_type` smallint NOT NULL COMMENT '1菜单 2按钮/接口',
  `parent_id` bigint unsigned NOT NULL,
  `sort` int NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=28 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_role`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_role` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `role_code` varchar(64) NOT NULL COMMENT 'student/teacher/admin/dorm_manager',
  `role_name` varchar(64) NOT NULL,
  `data_scope` smallint NOT NULL COMMENT '1本人 2本班 3本院 4楼栋 5全部',
  `description` varchar(255) DEFAULT NULL,
  `status` smallint NOT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_role_permission`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_role_permission` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `role_id` bigint unsigned NOT NULL,
  `perm_id` bigint unsigned NOT NULL,
  PRIMARY KEY (`id`),
  KEY `role_id` (`role_id`),
  KEY `perm_id` (`perm_id`),
  CONSTRAINT `sys_role_permission_ibfk_1` FOREIGN KEY (`role_id`) REFERENCES `sys_role` (`id`),
  CONSTRAINT `sys_role_permission_ibfk_2` FOREIGN KEY (`perm_id`) REFERENCES `sys_permission` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=59 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_user`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_user` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `username` varchar(64) NOT NULL COMMENT '登录账号（学号/工号）',
  `password_hash` varchar(128) NOT NULL COMMENT 'bcrypt 密码哈希',
  `real_name` varchar(64) NOT NULL COMMENT '姓名',
  `user_type` smallint NOT NULL COMMENT '1学生 2教师 3管理员',
  `gender` smallint NOT NULL COMMENT '0未知 1男 2女',
  `mobile` varchar(32) DEFAULT NULL COMMENT '手机号（脱敏展示）',
  `email` varchar(128) DEFAULT NULL,
  `avatar` varchar(255) DEFAULT NULL,
  `status` smallint NOT NULL COMMENT '1正常 0禁用',
  `last_login_ip` varchar(64) DEFAULT NULL,
  `last_login_time` datetime(3) DEFAULT NULL,
  `pwd_reset_flag` tinyint(1) NOT NULL COMMENT '是否重置密码',
  `fail_count` smallint NOT NULL COMMENT '连续登录失败次数',
  `locked_until` datetime(3) DEFAULT NULL,
  `remark` varchar(500) DEFAULT NULL,
  `perms_hash` varchar(64) DEFAULT NULL COMMENT '权限快照哈希，用于令牌即时失效（P0-2b）',
  `create_by` bigint unsigned DEFAULT NULL,
  `update_by` bigint unsigned DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `sys_user_role`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `sys_user_role` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned NOT NULL,
  `role_id` bigint unsigned NOT NULL,
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  KEY `role_id` (`role_id`),
  CONSTRAINT `sys_user_role_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `sys_user` (`id`),
  CONSTRAINT `sys_user_role_ibfk_2` FOREIGN KEY (`role_id`) REFERENCES `sys_role` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `teacher_profile`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `teacher_profile` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` bigint unsigned NOT NULL,
  `teacher_no` varchar(32) NOT NULL,
  `college_id` bigint unsigned DEFAULT NULL,
  `title` varchar(64) DEFAULT NULL,
  `department` varchar(128) DEFAULT NULL,
  `office_phone` varchar(32) DEFAULT NULL,
  `manage_buildings` json DEFAULT NULL COMMENT '管辖楼栋ID列表',
  `manage_classes` json DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `user_id` (`user_id`),
  KEY `college_id` (`college_id`),
  CONSTRAINT `teacher_profile_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `sys_user` (`id`),
  CONSTRAINT `teacher_profile_ibfk_2` FOREIGN KEY (`college_id`) REFERENCES `college` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `ticket`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ticket` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `ticket_no` varchar(32) NOT NULL,
  `type` smallint NOT NULL COMMENT '1住宿 2调宿 3退宿 4报修 5其他',
  `title` varchar(200) NOT NULL,
  `content` text NOT NULL,
  `applicant_id` bigint unsigned NOT NULL,
  `applicant_name` varchar(64) DEFAULT NULL,
  `current_handler_id` bigint unsigned DEFAULT NULL,
  `status` smallint NOT NULL COMMENT '1待审 2通过 3驳回 4完成 5取消',
  `priority` smallint NOT NULL,
  `expect_date` date DEFAULT NULL,
  `target_building_id` bigint unsigned DEFAULT NULL,
  `target_room_id` bigint unsigned DEFAULT NULL,
  `target_bed_id` bigint unsigned DEFAULT NULL,
  `source_room_id` bigint unsigned DEFAULT NULL,
  `repair_location` varchar(128) DEFAULT NULL,
  `repair_category` varchar(64) DEFAULT NULL,
  `submit_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `finish_time` datetime(3) DEFAULT NULL,
  `due_time` datetime(3) DEFAULT NULL,
  `version` int NOT NULL COMMENT '乐观锁版本号',
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `applicant_id` (`applicant_id`),
  CONSTRAINT `ticket_ibfk_1` FOREIGN KEY (`applicant_id`) REFERENCES `sys_user` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `ticket_attachment`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ticket_attachment` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `ticket_id` bigint unsigned NOT NULL,
  `file_name` varchar(255) NOT NULL,
  `file_url` varchar(512) NOT NULL,
  `file_size` int DEFAULT NULL,
  `file_type` varchar(64) DEFAULT NULL,
  `uploader_id` bigint unsigned DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `ticket_id` (`ticket_id`),
  CONSTRAINT `ticket_attachment_ibfk_1` FOREIGN KEY (`ticket_id`) REFERENCES `ticket` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `ticket_flow`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `ticket_flow` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `ticket_id` bigint unsigned NOT NULL,
  `action` varchar(32) NOT NULL,
  `from_status` smallint DEFAULT NULL,
  `to_status` smallint DEFAULT NULL,
  `operator_id` bigint unsigned DEFAULT NULL,
  `operator_name` varchar(64) DEFAULT NULL,
  `opinion` varchar(1000) DEFAULT NULL,
  `attachments` json DEFAULT NULL,
  `operate_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`id`),
  KEY `ticket_id` (`ticket_id`),
  CONSTRAINT `ticket_flow_ibfk_1` FOREIGN KEY (`ticket_id`) REFERENCES `ticket` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `util_bill`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `util_bill` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `bill_no` varchar(32) NOT NULL,
  `room_id` bigint unsigned NOT NULL,
  `building_id` bigint unsigned NOT NULL,
  `period` varchar(7) NOT NULL,
  `water_usage` decimal(12,2) NOT NULL,
  `electric_usage` decimal(12,2) NOT NULL,
  `water_fee` decimal(12,2) NOT NULL,
  `electric_fee` decimal(12,2) NOT NULL,
  `free_water` decimal(12,2) NOT NULL,
  `free_electric` decimal(12,2) NOT NULL,
  `total_fee` decimal(12,2) NOT NULL,
  `late_fee` decimal(12,2) NOT NULL,
  `payable_fee` decimal(12,2) NOT NULL,
  `paid_fee` decimal(12,2) NOT NULL,
  `pay_status` smallint NOT NULL COMMENT '0未缴 1部分 2清 3免',
  `bill_status` smallint NOT NULL,
  `due_date` date DEFAULT NULL,
  `pay_time` datetime(3) DEFAULT NULL,
  `resident_count` int NOT NULL,
  `generate_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `remark` varchar(255) DEFAULT NULL,
  `create_by` bigint unsigned DEFAULT NULL,
  `update_by` bigint unsigned DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `room_id` (`room_id`),
  KEY `building_id` (`building_id`),
  CONSTRAINT `util_bill_ibfk_1` FOREIGN KEY (`room_id`) REFERENCES `dorm_room` (`id`),
  CONSTRAINT `util_bill_ibfk_2` FOREIGN KEY (`building_id`) REFERENCES `dorm_building` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `util_meter`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `util_meter` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `room_id` bigint unsigned NOT NULL,
  `meter_type` smallint NOT NULL COMMENT '1水 2电',
  `meter_no` varchar(64) NOT NULL,
  `init_reading` decimal(12,2) NOT NULL,
  `last_reading` decimal(12,2) NOT NULL,
  `status` smallint NOT NULL,
  `install_time` datetime(3) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `room_id` (`room_id`),
  CONSTRAINT `util_meter_ibfk_1` FOREIGN KEY (`room_id`) REFERENCES `dorm_room` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `util_payment`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `util_payment` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `bill_id` bigint unsigned NOT NULL,
  `pay_amount` decimal(12,2) NOT NULL,
  `pay_channel` smallint NOT NULL,
  `pay_method` varchar(64) DEFAULT NULL,
  `trade_no` varchar(128) DEFAULT NULL,
  `payer_id` bigint unsigned DEFAULT NULL,
  `operator_id` bigint unsigned DEFAULT NULL,
  `pay_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `remark` varchar(255) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `bill_id` (`bill_id`),
  CONSTRAINT `util_payment_ibfk_1` FOREIGN KEY (`bill_id`) REFERENCES `util_bill` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `util_price`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `util_price` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `price_type` smallint NOT NULL COMMENT '1水 2电',
  `tier_no` int NOT NULL,
  `tier_start` decimal(12,2) NOT NULL,
  `tier_end` decimal(12,2) DEFAULT NULL,
  `unit_price` decimal(10,4) NOT NULL,
  `free_quota` decimal(12,2) NOT NULL,
  `effective_date` date NOT NULL,
  `expire_date` date DEFAULT NULL,
  `status` smallint NOT NULL,
  `remark` varchar(255) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `update_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
DROP TABLE IF EXISTS `util_reading`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `util_reading` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `meter_id` bigint unsigned NOT NULL,
  `room_id` bigint unsigned NOT NULL,
  `meter_type` smallint NOT NULL,
  `period` varchar(7) NOT NULL COMMENT '账期 YYYY-MM',
  `reading_value` decimal(12,2) NOT NULL,
  `usage_amount` decimal(12,2) NOT NULL,
  `reader_id` bigint unsigned DEFAULT NULL,
  `read_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `remark` varchar(255) DEFAULT NULL,
  `create_time` datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  `is_deleted` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  KEY `meter_id` (`meter_id`),
  KEY `room_id` (`room_id`),
  CONSTRAINT `util_reading_ibfk_1` FOREIGN KEY (`meter_id`) REFERENCES `util_meter` (`id`),
  CONSTRAINT `util_reading_ibfk_2` FOREIGN KEY (`room_id`) REFERENCES `dorm_room` (`id`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

