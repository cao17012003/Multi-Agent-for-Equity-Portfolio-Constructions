import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  RefreshControl,
  TouchableOpacity,
} from 'react-native';
import { Card, Title, Paragraph, Chip, ActivityIndicator, FAB } from 'react-native-paper';
import Icon from 'react-native-vector-icons/MaterialIcons';
import * as Animatable from 'react-native-animatable';

import ApiService from '../services/ApiService';
import { Portfolio, PortfolioItem } from '../types';

export default function PortfolioScreen({ navigation }: any) {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    loadPortfolio();
  }, []);

  const loadPortfolio = async () => {
    try {
      setLoading(true);
      const response = await ApiService.getPortfolio();
      
      if (response.success && response.data) {
        setPortfolio(response.data);
      }
    } catch (error) {
      console.error('Error loading portfolio:', error);
    } finally {
      setLoading(false);
    }
  };

  const onRefresh = async () => {
    setRefreshing(true);
    await loadPortfolio();
    setRefreshing(false);
  };

  const getChangeColor = (change: number) => {
    return change >= 0 ? '#4CAF50' : '#F44336';
  };

  const getChangeIcon = (change: number) => {
    return change >= 0 ? 'trending-up' : 'trending-down';
  };

  const renderPortfolioItem = (item: PortfolioItem, index: number) => (
    <Animatable.View 
      key={item.ticker}
      animation="fadeInUp" 
      delay={index * 100}
    >
      <Card style={styles.positionCard}>
        <Card.Content>
          <View style={styles.positionHeader}>
            <View style={styles.positionLeft}>
              <Text style={styles.tickerSymbol}>{item.ticker}</Text>
              <Text style={styles.positionShares}>{item.shares.toLocaleString()} cổ phiếu</Text>
            </View>
            <View style={styles.positionRight}>
              <Text style={styles.positionValue}>
                {item.value.toLocaleString('vi-VN')} VND
              </Text>
              <View style={styles.positionChange}>
                <Icon 
                  name={getChangeIcon(item.change)} 
                  size={16} 
                  color={getChangeColor(item.change)} 
                />
                <Text style={[styles.changeText, { color: getChangeColor(item.change) }]}>
                  {item.change >= 0 ? '+' : ''}{item.change.toLocaleString('vi-VN')} VND ({item.changePercent.toFixed(2)}%)
                </Text>
              </View>
            </View>
          </View>
          
          <View style={styles.positionDetails}>
            <View style={styles.detailItem}>
              <Text style={styles.detailLabel}>Giá mua TB:</Text>
              <Text style={styles.detailValue}>{item.avgPrice.toLocaleString('vi-VN')} VND</Text>
            </View>
            <View style={styles.detailItem}>
              <Text style={styles.detailLabel}>Giá hiện tại:</Text>
              <Text style={styles.detailValue}>{item.currentPrice.toLocaleString('vi-VN')} VND</Text>
            </View>
            <View style={styles.detailItem}>
              <Text style={styles.detailLabel}>Tỷ trọng:</Text>
              <Text style={styles.detailValue}>
                {portfolio ? ((item.value / portfolio.totalValue) * 100).toFixed(1) : '0'}%
              </Text>
            </View>
          </View>
        </Card.Content>
      </Card>
    </Animatable.View>
  );

  if (loading) {
    return (
      <View style={styles.loadingContainer}>
        <ActivityIndicator size="large" color="#2196F3" />
        <Text style={styles.loadingText}>Đang tải danh mục...</Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <ScrollView 
        style={styles.scrollView}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} />
        }
      >
        {/* Portfolio Summary */}
        <Animatable.View animation="fadeInDown" delay={200}>
          <Card style={styles.summaryCard}>
            <Card.Content>
              <Title style={styles.summaryTitle}>Tổng quan danh mục</Title>
              {portfolio && (
                <>
                  <Text style={styles.totalValue}>
                    {portfolio.totalValue.toLocaleString('vi-VN')} VND
                  </Text>
                  <View style={styles.totalChange}>
                    <Icon 
                      name={getChangeIcon(portfolio.totalChange)} 
                      size={24} 
                      color={getChangeColor(portfolio.totalChange)} 
                    />
                    <Text style={[styles.totalChangeText, { color: getChangeColor(portfolio.totalChange) }]}>
                      {portfolio.totalChange >= 0 ? '+' : ''}{portfolio.totalChange.toLocaleString('vi-VN')} VND
                    </Text>
                    <Text style={[styles.totalChangePercent, { color: getChangeColor(portfolio.totalChange) }]}>
                      ({portfolio.totalChangePercent.toFixed(2)}%)
                    </Text>
                  </View>
                </>
              )}
            </Card.Content>
          </Card>
        </Animatable.View>

        {/* Positions */}
        <Animatable.View animation="fadeInUp" delay={400}>
          <Card style={styles.positionsCard}>
            <Card.Content>
              <Title style={styles.positionsTitle}>Vị thế đầu tư</Title>
              {portfolio && portfolio.positions.length > 0 ? (
                portfolio.positions.map((item, index) => renderPortfolioItem(item, index))
              ) : (
                <View style={styles.emptyState}>
                  <Icon name="account-balance-wallet" size={48} color="#CCC" />
                  <Text style={styles.emptyText}>Chưa có vị thế nào</Text>
                  <Text style={styles.emptySubtext}>Bắt đầu đầu tư để xem danh mục của bạn</Text>
                </View>
              )}
            </Card.Content>
          </Card>
        </Animatable.View>

        {/* Performance Metrics */}
        {portfolio && portfolio.positions.length > 0 && (
          <Animatable.View animation="fadeInUp" delay={600}>
            <Card style={styles.metricsCard}>
              <Card.Content>
                <Title style={styles.metricsTitle}>Chỉ số hiệu suất</Title>
                <View style={styles.metricsGrid}>
                  <View style={styles.metricItem}>
                    <Text style={styles.metricLabel}>Tổng lợi nhuận</Text>
                    <Text style={[styles.metricValue, { color: getChangeColor(portfolio.totalChange) }]}>
                      {portfolio.totalChange >= 0 ? '+' : ''}{portfolio.totalChange.toLocaleString('vi-VN')} VND
                    </Text>
                  </View>
                  <View style={styles.metricItem}>
                    <Text style={styles.metricLabel}>Tỷ lệ lợi nhuận</Text>
                    <Text style={[styles.metricValue, { color: getChangeColor(portfolio.totalChange) }]}>
                      {portfolio.totalChangePercent >= 0 ? '+' : ''}{portfolio.totalChangePercent.toFixed(2)}%
                    </Text>
                  </View>
                  <View style={styles.metricItem}>
                    <Text style={styles.metricLabel}>Số vị thế</Text>
                    <Text style={styles.metricValue}>{portfolio.positions.length}</Text>
                  </View>
                  <View style={styles.metricItem}>
                    <Text style={styles.metricLabel}>Vị thế có lãi</Text>
                    <Text style={[styles.metricValue, { color: '#4CAF50' }]}>
                      {portfolio.positions.filter(p => p.change > 0).length}
                    </Text>
                  </View>
                </View>
              </Card.Content>
            </Card>
          </Animatable.View>
        )}
      </ScrollView>

      {/* Floating Action Button */}
      <FAB
        style={styles.fab}
        icon="add"
        onPress={() => {
          // Navigate to add position screen
          console.log('Add new position');
        }}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F5F5F5',
  },
  scrollView: {
    flex: 1,
  },
  loadingContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  loadingText: {
    marginTop: 10,
    fontSize: 16,
    color: '#666',
  },
  summaryCard: {
    margin: 16,
    elevation: 4,
    backgroundColor: '#2196F3',
  },
  summaryTitle: {
    color: 'white',
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 10,
  },
  totalValue: {
    fontSize: 28,
    fontWeight: 'bold',
    color: 'white',
    marginBottom: 10,
  },
  totalChange: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  totalChangeText: {
    fontSize: 16,
    fontWeight: '600',
    marginLeft: 5,
    color: 'white',
  },
  totalChangePercent: {
    fontSize: 14,
    marginLeft: 5,
    color: 'white',
  },
  positionsCard: {
    margin: 16,
    marginTop: 0,
    elevation: 4,
  },
  positionsTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 10,
  },
  positionCard: {
    marginBottom: 12,
    elevation: 2,
  },
  positionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginBottom: 10,
  },
  positionLeft: {
    flex: 1,
  },
  tickerSymbol: {
    fontSize: 18,
    fontWeight: 'bold',
    color: '#2196F3',
  },
  positionShares: {
    fontSize: 12,
    color: '#666',
    marginTop: 2,
  },
  positionRight: {
    alignItems: 'flex-end',
  },
  positionValue: {
    fontSize: 16,
    fontWeight: '600',
    color: '#333',
  },
  positionChange: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 5,
  },
  changeText: {
    fontSize: 12,
    fontWeight: '600',
    marginLeft: 3,
  },
  positionDetails: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginTop: 10,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: '#E0E0E0',
  },
  detailItem: {
    alignItems: 'center',
  },
  detailLabel: {
    fontSize: 10,
    color: '#666',
    marginBottom: 2,
  },
  detailValue: {
    fontSize: 12,
    fontWeight: '600',
    color: '#333',
  },
  emptyState: {
    alignItems: 'center',
    paddingVertical: 40,
  },
  emptyText: {
    fontSize: 16,
    color: '#666',
    marginTop: 10,
  },
  emptySubtext: {
    fontSize: 12,
    color: '#999',
    marginTop: 5,
    textAlign: 'center',
  },
  metricsCard: {
    margin: 16,
    marginTop: 0,
    elevation: 4,
  },
  metricsTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 15,
  },
  metricsGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
  },
  metricItem: {
    width: '48%',
    alignItems: 'center',
    marginBottom: 15,
  },
  metricLabel: {
    fontSize: 12,
    color: '#666',
    marginBottom: 5,
  },
  metricValue: {
    fontSize: 16,
    fontWeight: 'bold',
  },
  fab: {
    position: 'absolute',
    margin: 16,
    right: 0,
    bottom: 0,
    backgroundColor: '#2196F3',
  },
});
