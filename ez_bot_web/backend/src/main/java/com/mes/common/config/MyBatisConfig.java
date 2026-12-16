package com.mes.common.config;

import javax.sql.DataSource;

import org.apache.ibatis.session.SqlSessionFactory;
import org.mybatis.spring.SqlSessionFactoryBean;
import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.boot.autoconfigure.jdbc.DataSourceProperties;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;

import com.zaxxer.hikari.HikariDataSource;

/**
 * 기본(ez_mate 스키마) DataSource + MyBatis 설정.
 *
 * <p>
 * 원래는 스프링 부트 자동설정(spring.datasource)이 DataSource를 만들어 줬지만,
 * {@link BotDataSourceConfig}가 DataSource 빈을 하나 더 만들면 자동설정은 물러난다
 * (DataSource 빈이 이미 있으면 만들지 않는다). 그래서 기본 DataSource도 여기서 직접 만들고,
 * 같은 spring.datasource 설정을 그대로 읽게 한다 — application.yml은 바꿀 필요가 없다.
 * </p>
 *
 * <p>
 * 여기 빈은 전부 {@code @Primary}다. 이름을 지정하지 않고 {@code @Autowired SqlSessionTemplate}로
 * 받는 기존 코드(ScadaDao 등)는 계속 이쪽을 받는다. ez_bot_mes를 쓰는 코드는
 * {@code @Qualifier("botSqlSessionTemplate")}로 따로 받는다.
 * </p>
 *
 * <ul>
 *   <li>mapper XML: {@code resources/mapper/scada/**}만 읽는다. {@code mapper/bot}은
 *       bot 쪽 팩토리가 읽으므로 여기서 같이 읽으면 엉뚱한 DB로 쿼리가 나간다.</li>
 *   <li>{@code mapUnderscoreToCamelCase} — DB의 user_name을 자바의 userName으로 자동 매핑.</li>
 * </ul>
 */
@Configuration
public class MyBatisConfig {

    @Bean
    @Primary
    @ConfigurationProperties("spring.datasource")
    public DataSourceProperties dataSourceProperties() {
        return new DataSourceProperties();
    }

    /** spring.datasource.hikari.* (initialization-fail-timeout 등)도 그대로 적용된다. */
    @Bean
    @Primary
    @ConfigurationProperties("spring.datasource.hikari")
    public HikariDataSource dataSource(DataSourceProperties dataSourceProperties) {
        return dataSourceProperties.initializeDataSourceBuilder().type(HikariDataSource.class).build();
    }

    @Bean
    @Primary
    public SqlSessionFactory sqlSessionFactory(DataSource dataSource) throws Exception {
        SqlSessionFactoryBean factoryBean = new SqlSessionFactoryBean();
        factoryBean.setDataSource(dataSource);
        factoryBean.setTypeAliasesPackage("com.mes");
        // 2026-12-02: SCADA 화면을 지우면서 mapper/scada 도 지웠다 — 이 기본 연결에는 매퍼가 없다

        org.apache.ibatis.session.Configuration configuration = new org.apache.ibatis.session.Configuration();
        configuration.setMapUnderscoreToCamelCase(true);
        factoryBean.setConfiguration(configuration);

        return factoryBean.getObject();
    }

    @Bean
    @Primary
    public SqlSessionTemplate sqlSessionTemplate(SqlSessionFactory sqlSessionFactory) {
        return new SqlSessionTemplate(sqlSessionFactory);
    }
}
