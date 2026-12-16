package com.mes.common.config;

import javax.sql.DataSource;

import org.apache.ibatis.session.SqlSessionFactory;
import org.mybatis.spring.SqlSessionFactoryBean;
import org.mybatis.spring.SqlSessionTemplate;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;

import com.zaxxer.hikari.HikariDataSource;

/**
 * EZ BOT 관리화면용 두 번째 DataSource(ez_bot_mes 스키마) + MyBatis 설정.
 *
 * <p>
 * ez_bot(JSP 프로젝트)의 root-context.xml에 있던 botDataSource / botSqlSessionFactory /
 * botSession / botTransactionManager / botJdbcTemplate을 그대로 옮긴 것이다.
 * 접속 정보는 application.yml의 bot.datasource.* 에서 읽는다.
 * </p>
 *
 * <ul>
 *   <li>bot DAO는 {@code @Qualifier("botSqlSessionTemplate")}로 받는다. 이름을 빼먹으면
 *       {@code @Primary}인 ez_mate 쪽이 주입되어 "테이블이 없다" 오류가 난다.</li>
 *   <li>트랜잭션이 필요하면 {@code @Transactional("botTransactionManager")}로 쓴다.</li>
 *   <li>mapper XML은 {@code resources/mapper/bot/**}만 읽는다.</li>
 *   <li>mapUnderscoreToCamelCase는 켜지 않는다. ez_bot 원본이 기본 설정으로 돌았고,
 *       쿼리들이 컬럼마다 AS 별칭을 직접 달아 두었기 때문이다.</li>
 * </ul>
 */
@Configuration
public class BotDataSourceConfig {

    /** 기본 DataSource와 달리 HikariDataSource에 바로 바인딩하므로 url이 아니라 jdbc-url 키를 쓴다. */
    @Bean
    @ConfigurationProperties("bot.datasource")
    public HikariDataSource botDataSource() {
        return new HikariDataSource();
    }

    @Bean
    public SqlSessionFactory botSqlSessionFactory(@Qualifier("botDataSource") DataSource botDataSource)
            throws Exception {
        SqlSessionFactoryBean factoryBean = new SqlSessionFactoryBean();
        factoryBean.setDataSource(botDataSource);
        factoryBean.setTypeAliasesPackage("com.mes.domain.bot");
        factoryBean.setMapperLocations(
                new PathMatchingResourcePatternResolver().getResources("classpath:mapper/bot/**/*.xml"));
        return factoryBean.getObject();
    }

    @Bean
    public SqlSessionTemplate botSqlSessionTemplate(
            @Qualifier("botSqlSessionFactory") SqlSessionFactory botSqlSessionFactory) {
        return new SqlSessionTemplate(botSqlSessionFactory);
    }

    @Bean
    public DataSourceTransactionManager botTransactionManager(@Qualifier("botDataSource") DataSource botDataSource) {
        return new DataSourceTransactionManager(botDataSource);
    }

    /** BotAdmSysService(연동/동기화), BotAdmConfig(시스템 설정)가 SQL을 직접 실행할 때 쓴다. */
    @Bean
    public JdbcTemplate botJdbcTemplate(@Qualifier("botDataSource") DataSource botDataSource) {
        return new JdbcTemplate(botDataSource);
    }

    /**
     * 기본(ez_mate) 트랜잭션 매니저.
     *
     * <p>
     * 위의 botTransactionManager가 생기는 순간 스프링 부트가 기본 트랜잭션 매니저를
     * 만들지 않는다(트랜잭션 매니저가 이미 있으면 물러난다). 그러면 이름 없이 쓴
     * {@code @Transactional}이 bot DB에 걸려 버리므로, 기본 것을 직접 만들어 @Primary로 둔다.
     * </p>
     */
    @Bean
    @Primary
    public DataSourceTransactionManager transactionManager(DataSource dataSource) {
        return new DataSourceTransactionManager(dataSource);
    }
}
