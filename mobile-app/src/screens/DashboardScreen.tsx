import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  RefreshControl,
  TouchableOpacity,
  Dimensions,
} from 'react-native';
import { Card, Title, Paragraph, Chip, ActivityIndicator } from 'react-native-paper';
import { LineChart } from 'react-native-chart-kit';
import Icon from 'react-native-vector-icons/MaterialIcons';
import * as Animatable from 'react-native-animatable';

import ApiService from '../services/ApiService';
import { Portfolio, WatchlistItem, Analysis } from '../types';

const { width } = Dimensions.get('window');

export default function DashboardScreen({ navigation }: any) {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    loadData();
  }, []);

  const loadData = async () => {
    try {
      setLoading(true);
      const [portfolioRes, watchlistRes] = await Promise.all([
        ApiService.getPortfolio(),
        ApiService.getWatchlist(),
      ]);

      if (portfolioRes.success && portfolioRes.data) {
        setPortfolio(portfolioRes.data);
      }

      if (watchlistRes.success && watchlistRes.data) {
        setWatchlist(watchlistRes.data);
      }
    } catch (error) {
      console.error('Error loading dashboard data:', error);
    } finally {
      setLoading(false);
    }
  };

  const onRefresh = async () => {
    setRefreshing(true);
    await loadData();
    setRefreshing(false);
  };

  const getRecommendationColor = (recommendation: string) => {
    switch (recommendation) {
      case 'BUY': return '#4CAF50';
      case 'SELL': return '#F44336';
      default: return '#FF9800';
    }
  };

  const getChangeColor = (change: number) => {
    return change >= 0 ? '#4CAF50' : '#F44336';
  };

  if (loading) {
    return (
      <View style={styles.loadingContainer}>
        <ActivityIndicator size="large" color="#2196F3" />
        <Text style={styles.loadingText}>Đang tải dữ liệu...</Text>
      </View>
    );
  }

  return (
    <ScrollView 
      style={styles.container}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={onRefresh} />
      }
    >
      {/* Portfolio Summary */}
      <Animatable.View animation="fadeInDown" delay={200}>
        <Card style={styles.card}>
          <Card.Content>
            <Title style={styles.cardTitle}>Tổng quan danh mục</Title>
            {portfolio && (
              <>
                <Text style={styles.totalValue}>
                  {portfolio.totalValue.toLocaleString('vi-VN')} VND
                </Text>
                <View style={styles.changeContainer}>
                  <Icon 
                    name={portfolio.totalChange >= 0 ? 'trending-up' : 'trending-down'} 
                    size={20} 
                    color={getChangeColor(portfolio.totalChange)} 
                  />
                  <Text style={[styles.changeText, { color: getChangeColor(portfolio.totalChange) }]}>
                    {portfolio.totalChange.toLocaleString('vi-VN')} VND ({portfolio.totalChangePercent.toFixed(2)}%)
                  </Text>
                </View>
              </>
            )}
          </Card.Content>
        </Card>
      </Animatable.View>

      {/* Quick Actions */}
      <Animatable.View animation="fadeInUp" delay={400}>
        <Card style={styles.card}>
          <Card.Content>
            <Title style={styles.cardTitle}>Thao tác nhanh</Title>
            <View style={styles.quickActions}>
              <TouchableOpacity 
                style={styles.actionButton}
                onPress={() => navigation.navigate('Analysis')}
              >
                <Icon name="analytics" size={24} color="#2196F3" />
                <Text style={styles.actionText}>Phân tích</Text>
              </TouchableOpacity>
              <TouchableOpacity 
                style={styles.actionButton}
                onPress={() => navigation.navigate('Portfolio')}
              >
                <Icon name="account-balance-wallet" size={24} color="#2196F3" />
                <Text style={styles.actionText}>Danh mục</Text>
              </TouchableOpacity>
              <TouchableOpacity 
                style={styles.actionButton}
                onPress={() => navigation.navigate('News')}
              >
                <Icon name="newspaper" size={24} color="#2196F3" />
                <Text style={styles.actionText}>Tin tức</Text>
              </TouchableOpacity>
            </View>
          </Card.Content>
        </Card>
      </Animatable.View>

      {/* Watchlist */}
      <Animatable.View animation="fadeInUp" delay={600}>
        <Card style={styles.card}>
          <Card.Content>
            <Title style={styles.cardTitle}>Danh sách theo dõi</Title>
            {watchlist.map((item, index) => (
              <TouchableOpacity
                key={item.ticker}
                style={styles.watchlistItem}
                onPress={() => navigation.navigate('TickerDetail', { ticker: item.ticker })}
              >
                <View style={styles.watchlistLeft}>
                  <Text style={styles.tickerSymbol}>{item.ticker}</Text>
                  <Text style={styles.tickerName}>{item.name}</Text>
                </View>
                <View style={styles.watchlistRight}>
                  <Text style={styles.tickerPrice}>
                    {item.currentPrice.toLocaleString('vi-VN')} VND
                  </Text>
                  <View style={styles.tickerChange}>
                    <Text style={[styles.changeText, { color: getChangeColor(item.change) }]}>
                      {item.change >= 0 ? '+' : ''}{item.change.toFixed(2)} ({item.changePercent.toFixed(2)}%)
                    </Text>
                    <Chip 
                      style={[styles.recommendationChip, { backgroundColor: getRecommendationColor(item.recommendation) }]}
                      textStyle={styles.chipText}
                    >
                      {item.recommendation}
                    </Chip>
                  </View>
                </View>
              </TouchableOpacity>
            ))}
          </Card.Content>
        </Card>
      </Animatable.View>

      {/* Market Chart Placeholder */}
      <Animatable.View animation="fadeInUp" delay={800}>
        <Card style={styles.card}>
          <Card.Content>
            <Title style={styles.cardTitle}>Biểu đồ thị trường</Title>
            <View style={styles.chartContainer}>
              <Text style={styles.chartPlaceholder}>
                Biểu đồ sẽ được hiển thị ở đây
              </Text>
            </View>
          </Card.Content>
        </Card>
      </Animatable.View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F5F5F5',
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
  card: {
    margin: 16,
    elevation: 4,
  },
  cardTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 10,
  },
  totalValue: {
    fontSize: 24,
    fontWeight: 'bold',
    color: '#2196F3',
    marginBottom: 5,
  },
  changeContainer: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  changeText: {
    fontSize: 14,
    fontWeight: '600',
    marginLeft: 5,
  },
  quickActions: {
    flexDirection: 'row',
    justifyContent: 'space-around',
    marginTop: 10,
  },
  actionButton: {
    alignItems: 'center',
    padding: 10,
  },
  actionText: {
    marginTop: 5,
    fontSize: 12,
    color: '#666',
  },
  watchlistItem: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 10,
    borderBottomWidth: 1,
    borderBottomColor: '#E0E0E0',
  },
  watchlistLeft: {
    flex: 1,
  },
  tickerSymbol: {
    fontSize: 16,
    fontWeight: 'bold',
    color: '#2196F3',
  },
  tickerName: {
    fontSize: 12,
    color: '#666',
    marginTop: 2,
  },
  watchlistRight: {
    alignItems: 'flex-end',
  },
  tickerPrice: {
    fontSize: 14,
    fontWeight: '600',
    color: '#333',
  },
  tickerChange: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 5,
  },
  recommendationChip: {
    marginLeft: 10,
    height: 24,
  },
  chipText: {
    color: 'white',
    fontSize: 10,
    fontWeight: 'bold',
  },
  chartContainer: {
    height: 200,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: '#F9F9F9',
    borderRadius: 8,
  },
  chartPlaceholder: {
    color: '#666',
    fontSize: 14,
  },
});
